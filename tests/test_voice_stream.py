"""Streaming Sarvam voice against a local stand-in for Sarvam's text-to-speech websocket."""
import base64
import hashlib
import json
import os
import socketserver
import struct
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from tests.test_sarvam import FakeSarvam, SarvamCase, tone_wav
from tradecall import sarvam, voice_stream

AUDIO = [b'\x01\x00' * 300, b'\x02\x00' * 300]


class FakeVoice(socketserver.BaseRequestHandler):
    """Speaks just enough websocket: handshake, masked client frames, audio then a final event."""
    connections = 0
    received = []

    def read(self, n):
        while len(self.buffer) < n:
            data = self.request.recv(65536)
            if not data:
                raise EOFError
            self.buffer += data
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def send(self, message):
        data = json.dumps(message).encode()
        head = struct.pack('!BB', 0x81, len(data)) if len(data) < 126 else struct.pack('!BBH', 0x81, 126, len(data))
        self.request.sendall(head + data)

    def handle(self):
        self.buffer = b''
        try:
            while b'\r\n\r\n' not in self.buffer:
                self.buffer += self.request.recv(4096)
            head, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
            headers = dict(line.split(': ', 1) for line in head.decode().split('\r\n')[1:])
            headers = {k.lower(): v for k, v in headers.items()}
            if headers.get('api-subscription-key') != 'test-key':
                self.request.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
                return
            accept = base64.b64encode(hashlib.sha1(
                (headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC11B85').encode()).digest()).decode()
            self.request.sendall(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                                  f'Sec-WebSocket-Accept: {accept}\r\n\r\n').encode())
            FakeVoice.connections += 1
            text = ''
            while True:
                first, second = self.read(2)
                n = second & 0x7F
                if n == 126:
                    n = struct.unpack('!H', self.read(2))[0]
                mask = self.read(4)
                message = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(self.read(n))))
                FakeVoice.received.append(message)
                if message['type'] == 'text':
                    text = message['data']['text']
                if message['type'] == 'flush':
                    if 'FAIL' in text:
                        self.send({'type': 'error', 'data': {'message': 'Speaker not supported', 'code': 400}})
                        continue
                    for chunk in AUDIO:
                        self.send({'type': 'audio', 'data': {'content_type': 'audio/pcm',
                                                             'audio': base64.b64encode(chunk).decode()}})
                    self.send({'type': 'event', 'data': {'event_type': 'final'}})
        except (EOFError, OSError):
            pass


class StreamCase(SarvamCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.voice = socketserver.ThreadingTCPServer(('127.0.0.1', 0), FakeVoice)
        cls.voice.daemon_threads = True
        threading.Thread(target=cls.voice.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.voice.shutdown()
        cls.voice.server_close()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        FakeVoice.connections = 0
        FakeVoice.received = []
        for conns in voice_stream._pool.values():
            for conn in conns:
                conn.close()
        voice_stream._pool.clear()
        url = f'ws://127.0.0.1:{self.voice.server_address[1]}/text-to-speech/ws'
        for p in (mock.patch.object(voice_stream, 'WS', url), mock.patch.object(voice_stream, 'warm')):
            p.start()
            self.addCleanup(p.stop)


class Stream(StreamCase):
    def test_audio_arrives_in_chunks_with_the_documented_config(self):
        self.assertEqual(list(voice_stream.stream('नमस्ते', 'hi-IN')), AUDIO)
        self.assertEqual([m['type'] for m in FakeVoice.received], ['config', 'text', 'flush'])
        config = FakeVoice.received[0]['data']
        self.assertEqual((config['language_code'], config['speaker'], config['output_audio_codec'], config['speech_sample_rate']),
                         ('hi-IN', 'priya', 'linear16', voice_stream.RATE))
        self.assertEqual(FakeVoice.received[1]['data']['text'], 'नमस्ते')

    def test_a_finished_connection_is_reused(self):
        list(voice_stream.stream('one', 'en-IN'))
        list(voice_stream.stream('two', 'or-IN'))
        self.assertEqual(FakeVoice.connections, 1)
        self.assertEqual(FakeVoice.received[3]['data']['language_code'], 'od-IN')

    def test_an_abandoned_stream_is_closed_not_reused(self):
        audio = voice_stream.stream('one', 'hi-IN')
        next(audio)
        audio.close()  # a newer reply interrupted: unread audio must not reach the next reply
        voice_stream.warm.assert_called_once()
        self.assertEqual(list(voice_stream.stream('two', 'hi-IN')), AUDIO)
        self.assertEqual(FakeVoice.connections, 2)

    def test_rejected_key_and_sarvam_errors_are_speech_errors(self):
        with mock.patch.dict(os.environ, {'SARVAM_API_KEY': 'wrong'}):
            with self.assertRaisesRegex(sarvam.SpeechError, 'rejected'):
                next(voice_stream.stream('नमस्ते', 'hi-IN'))
        with self.assertRaisesRegex(sarvam.SpeechError, 'Speaker not supported'):
            next(voice_stream.stream('FAIL', 'hi-IN'))

    def test_no_stream_without_a_key_or_a_voice(self):
        with mock.patch.dict(os.environ, {'SARVAM_API_KEY': ''}):
            with self.assertRaises(sarvam.SpeechError):
                next(voice_stream.stream('नमस्ते', 'hi-IN'))
        with self.assertRaises(sarvam.SpeechError):
            next(voice_stream.stream('নমস্কাৰ', 'as-IN'))


class StreamRoute(StreamCase):
    def setUp(self):
        super().setUp()
        import app
        from tradecall.agent import Desk
        from tradecall.data import Catalog, initialize
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db = Path(directory.name) / 'desk.sqlite3'
        catalog = Catalog()
        initialize(db, catalog)

        class Quiet(app.Handler):
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
        server.desk = Desk(db, catalog)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f'http://127.0.0.1:{server.server_port}'
        self.call = self.request('/api/calls', {'retailer': 'R002'})[1]

    def request(self, path, payload):
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req) as response:
            body = response.read()
            kind = response.headers['Content-Type']
            return kind, json.loads(body) if kind.startswith('application/json') else body

    def test_streamed_playback_relays_pcm(self):
        kind, body = self.request('/api/playback', {'call': self.call['id'], 'stream': True})
        self.assertEqual(kind, f'audio/L16; rate={voice_stream.RATE}; channels=1')
        self.assertEqual(body, b''.join(AUDIO))
        self.assertIn('Modern Kirana Store', FakeVoice.received[1]['data']['text'])

    def test_stream_failure_falls_back_to_a_whole_reply(self):
        with mock.patch.object(voice_stream, 'WS', 'ws://127.0.0.1:9/closed'):
            kind, body = self.request('/api/playback', {'call': self.call['id'], 'stream': True})
        self.assertEqual(kind, 'audio/L16; rate=22050; channels=1')
        self.assertEqual(len(body), 2 * 2205 * 2)  # the two joined clips from the ordinary request
        self.assertEqual(FakeSarvam.seen[-1][0], '/text-to-speech')

    def test_without_stream_flag_the_wav_route_is_unchanged(self):
        kind, body = self.request('/api/playback', {'call': self.call['id']})
        self.assertEqual(kind, 'audio/wav')
        self.assertTrue(body.startswith(b'RIFF'))


if __name__ == '__main__':
    unittest.main()
