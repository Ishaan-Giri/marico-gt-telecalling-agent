"""Streaming Sarvam voice, so the agent starts speaking in about a second.

Sarvam's ordinary text-to-speech request answers only when the whole reply has been
synthesised, which takes about as long as the audio lasts (10-17 s for a read-back).
Its websocket sends audio as it is generated: the first chunk arrives in about 0.5 s.
Opening that websocket can itself take up to 5 s, so idle connections are kept open
and pinged, and a fresh one is prepared in the background whenever one is discarded.

The key stays on the server: the browser receives only raw 16-bit PCM.
"""
import base64
import json
import os
import socket
import ssl
import struct
import threading
import time
from urllib.parse import urlparse

from . import sarvam

WS = 'wss://api.sarvam.ai/text-to-speech/ws'
RATE = 22050
PING_EVERY = 25          # Sarvam closes connections idle for 60 s
POOL_SIZE = 2
_pool = {}               # model -> idle connections
_guard = threading.Lock()
_keeper = None


class Connection:
    """One websocket to Sarvam's streaming text-to-speech."""

    def __init__(self, model):
        url = urlparse(WS)
        port = url.port or (443 if url.scheme == 'wss' else 80)
        try:
            raw = socket.create_connection((url.hostname, port), timeout=10)
            self.sock = (ssl.create_default_context().wrap_socket(raw, server_hostname=url.hostname)
                         if url.scheme == 'wss' else raw)
            nonce = base64.b64encode(os.urandom(16)).decode()
            self.sock.sendall((f'GET {url.path}?model={model}&send_completion_event=true HTTP/1.1\r\n'
                               f'Host: {url.hostname}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                               f'Sec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n'
                               f'Api-Subscription-Key: {sarvam.key()}\r\n\r\n').encode())
            self.buffer = b''
            while b'\r\n\r\n' not in self.buffer:
                self.buffer += self._recv()
        except (OSError, EOFError) as exc:
            raise sarvam.SpeechError(f'Sarvam voice stream could not be opened ({exc}).') from None
        head, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
        status = head.split(b'\r\n', 1)[0].decode('latin-1')
        if ' 101 ' not in status + ' ':
            self.close()
            code = status.split()[1] if len(status.split()) > 1 else '?'
            hint = 'The API key was rejected.' if code in ('401', '403') else ''
            raise sarvam.SpeechError(f'Sarvam voice stream refused ({code}). {hint}'.strip())
        # Sarvam's proxy answers with a Sec-WebSocket-Accept that does not follow RFC 6455, so it is
        # not checked; the TLS connection to api.sarvam.ai already authenticates the server.
        if b'upgrade: websocket' not in head.lower():
            self.close()
            raise sarvam.SpeechError('Sarvam voice stream did not switch to a websocket.')
        self.model = model
        self.used = time.monotonic()

    def _recv(self):
        data = self.sock.recv(65536)
        if not data:
            raise EOFError('connection closed')
        return data

    def _take(self, n):
        while len(self.buffer) < n:
            self.buffer += self._recv()
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def _frame(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            head = struct.pack('!BB', 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            head = struct.pack('!BBH', 0x80 | opcode, 0xFE, n)
        else:
            head = struct.pack('!BBQ', 0x80 | opcode, 0xFF, n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, message):
        self._frame(0x1, json.dumps(message, ensure_ascii=False).encode())
        self.used = time.monotonic()

    def message(self):
        """The next JSON message from Sarvam. Answers pings; a close frame ends the stream."""
        parts = []
        while True:
            first, second = self._take(2)
            n = second & 0x7F
            if n == 126:
                n = struct.unpack('!H', self._take(2))[0]
            elif n == 127:
                n = struct.unpack('!Q', self._take(8))[0]
            mask = self._take(4) if second & 0x80 else None
            payload = self._take(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            opcode = first & 0x0F
            if opcode == 0x9:
                self._frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise EOFError('Sarvam closed the voice stream')
            parts.append(payload)
            if first & 0x80:
                return json.loads(b''.join(parts))

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _model():
    return os.environ.get('SARVAM_TTS_MODEL', 'bulbul:v3')


def _acquire(model):
    """(connection, whether it was kept open from an earlier reply)."""
    with _guard:
        idle = _pool.get(model, [])
        while idle:
            conn = idle.pop()
            if time.monotonic() - conn.used < 55:
                return conn, True
            conn.close()
    return Connection(model), False


def _release(conn):
    with _guard:
        idle = _pool.setdefault(conn.model, [])
        if len(idle) < POOL_SIZE:
            idle.append(conn)
            return
    conn.close()


def _keep_alive():
    while True:
        time.sleep(5)
        with _guard:
            idle = [c for conns in _pool.values() for c in conns]
        for conn in idle:
            if time.monotonic() - conn.used >= PING_EVERY:
                try:
                    with _guard:
                        if conn not in _pool.get(conn.model, []):
                            continue  # taken for a reply meanwhile
                        conn.send({'type': 'ping'})
                except OSError:
                    with _guard:
                        if conn in _pool.get(conn.model, []):
                            _pool[conn.model].remove(conn)
                    conn.close()


def warm():
    """Open a connection in the background so the first reply does not wait for it."""
    global _keeper
    if not sarvam.available():
        return
    if _keeper is None:
        _keeper = threading.Thread(target=_keep_alive, daemon=True, name='sarvam-keepalive')
        _keeper.start()

    def open_one():
        try:
            _release(Connection(_model()))
        except sarvam.SpeechError:
            pass
    threading.Thread(target=open_one, daemon=True, name='sarvam-warm').start()


def stream(text, locale):
    """Yield 16-bit mono PCM at RATE Hz as Sarvam generates the reply.

    Raises SpeechError before the first chunk if Sarvam cannot serve the request.
    If the listener stops early (a new reply interrupts), the connection is closed
    rather than reused, because unread audio would leak into the next reply."""
    if not sarvam.speaks(locale):
        raise sarvam.SpeechError('Sarvam voice is not available for this language.')
    model = _model()
    config = {'type': 'config', 'data': {
        'language_code': sarvam.code(locale),
        'speaker': os.environ.get('SARVAM_SPEAKER', 'priya'),
        'pace': float(os.environ.get('SARVAM_PACE', '1.0')),
        'speech_sample_rate': RATE,
        'output_audio_codec': 'linear16',
        'min_buffer_size': 30,
        'max_chunk_length': 150,
    }}
    for attempt in (1, 2):
        conn, reused = _acquire(model) if attempt == 1 else (Connection(model), False)
        finished = yielded = False
        try:
            conn.send(config)
            conn.send({'type': 'text', 'data': {'text': text[:2500]}})
            conn.send({'type': 'flush'})
            conn.sock.settimeout(20)
            while True:
                message = conn.message()
                kind = message.get('type')
                if kind == 'audio':
                    yielded = True
                    yield base64.b64decode(message['data']['audio'])
                elif kind == 'event' and message.get('data', {}).get('event_type') == 'final':
                    finished = True
                    return
                elif kind == 'error':
                    data = message.get('data', {})
                    raise sarvam.SpeechError(f"Sarvam voice error {data.get('code', '')}: {data.get('message', '')}".strip())
        except (OSError, EOFError, ValueError) as exc:
            if reused and not yielded:
                continue  # a kept-open connection had gone stale: try once more on a fresh one
            raise sarvam.SpeechError(f'Sarvam voice stream failed ({exc}).') from None
        finally:
            if finished:
                _release(conn)
            else:
                conn.close()
                if yielded or not reused or attempt == 2:
                    warm()  # have a fresh connection ready for the next reply
