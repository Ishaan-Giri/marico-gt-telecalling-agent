"""Sarvam speech client and server wiring, against a local stand-in for the Sarvam API."""
import base64
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from tradecall import sarvam


def tone_wav(frames=2205, rate=22050):
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', ''))
        wav.writeframes(b'\x10\x00' * frames)
    return out.getvalue()


class FakeSarvam(BaseHTTPRequestHandler):
    seen = []
    status = 200
    silent = False  # imitate Sarvam inventing a key term for near-silent audio

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        FakeSarvam.seen.append((self.path, dict(self.headers), body))
        if self.headers.get('api-subscription-key') != 'test-key' or FakeSarvam.status != 200:
            code = 403 if FakeSarvam.status == 200 else FakeSarvam.status
            payload = {'error': {'message': 'nope', 'code': 'invalid_api_key_error'}}
        elif self.path == '/speech-to-text':
            text = 'Parachute 500 ml ke 6 pack'
            if FakeSarvam.silent:
                text = 'Set Wet.' if b'name="keyterms"' in body else ''
            code, payload = 200, {'request_id': 'r1', 'transcript': text, 'language_code': 'hi-IN'}
        else:
            code, payload = 200, {'request_id': 'r2', 'audios': [base64.b64encode(tone_wav()).decode()] * 2}
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SarvamCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeSarvam)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.fake.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()
        cls.fake.server_close()

    def setUp(self):
        FakeSarvam.seen.clear()
        FakeSarvam.status = 200
        FakeSarvam.silent = False
        patches = [mock.patch.object(sarvam, 'API', self.base),
                   mock.patch.dict(os.environ, {'SARVAM_API_KEY': 'test-key'})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)


class Client(SarvamCase):
    def test_off_without_key(self):
        with mock.patch.dict(os.environ, {'SARVAM_API_KEY': ''}):
            self.assertFalse(sarvam.available())
            self.assertFalse(sarvam.speaks('hi-IN'))
            with self.assertRaises(sarvam.SpeechError):
                sarvam.transcribe(b'\0\0' * 16000, 'hi-IN')

    def test_transcribe_sends_wav_and_documented_fields(self):
        text, lang = sarvam.transcribe(b'\0\0' * 16000, 'hi-IN')
        self.assertEqual((text, lang), ('Parachute 500 ml ke 6 pack', 'hi-IN'))
        path, headers, body = FakeSarvam.seen[-1]
        self.assertEqual(path, '/speech-to-text')
        self.assertTrue(headers['Content-Type'].startswith('multipart/form-data; boundary='))
        for field in (b'name="model"\r\n\r\nsaaras:v4', b'name="mode"\r\n\r\ntranscribe',
                      b'name="language_code"\r\n\r\nunknown', b'name="keyterms"', b'filename="turn.wav"', b'RIFF'):
            self.assertIn(field, body)

    def test_brand_only_transcript_of_silence_is_dropped(self):
        FakeSarvam.silent = True
        self.assertEqual(sarvam.transcribe(b'\0\0' * 16000, 'hi-IN'), ('', 'hi-IN'))
        self.assertEqual(len(FakeSarvam.seen), 2)               # checked again without key terms
        self.assertNotIn(b'name="keyterms"', FakeSarvam.seen[1][2])

    def test_real_speech_is_transcribed_once(self):
        sarvam.transcribe(b'\0\0' * 16000, 'hi-IN')
        self.assertEqual(len(FakeSarvam.seen), 1)
        self.assertTrue(sarvam.only_brands('Parachute.'))
        self.assertFalse(sarvam.only_brands('Parachute 500 ml'))

    def test_odia_uses_sarvam_code_and_assamese_has_no_voice(self):
        self.assertTrue(sarvam.speaks('or-IN'))
        self.assertFalse(sarvam.speaks('as-IN'))
        sarvam.synthesize('ନମସ୍କାର', 'or-IN')
        self.assertEqual(json.loads(FakeSarvam.seen[-1][2])['language_code'], 'od-IN')

    def test_synthesize_joins_clips_into_one_wav(self):
        audio = sarvam.synthesize('नमस्ते', 'hi-IN')
        with wave.open(io.BytesIO(audio)) as wav:
            self.assertEqual(wav.getnframes(), 2 * 2205)
        body = json.loads(FakeSarvam.seen[-1][2])
        self.assertEqual((body['model'], body['speaker'], body['language_code']), ('bulbul:v3', 'priya', 'hi-IN'))

    def test_rejected_key_and_exhausted_credit_are_reported(self):
        with mock.patch.dict(os.environ, {'SARVAM_API_KEY': 'wrong'}):
            with self.assertRaisesRegex(sarvam.SpeechError, '403'):
                sarvam.transcribe(b'\0\0' * 16000, 'hi-IN')
        FakeSarvam.status = 402
        with self.assertRaisesRegex(sarvam.SpeechError, 'credits are used up'):
            sarvam.synthesize('नमस्ते', 'hi-IN')


class ServerWiring(SarvamCase):
    """The console's transcribe and playback routes use Sarvam when the key is set."""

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
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
        self.server.desk = Desk(db, catalog)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.call = self.post('/api/calls', {'retailer': 'R002'})

    def post(self, path, payload, kind='application/json'):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        request = urllib.request.Request(self.url + path, data=data, headers={'Content-Type': kind})
        with urllib.request.urlopen(request) as response:
            body = response.read()
            return json.loads(body) if response.headers.get_content_type() == 'application/json' else body

    def test_desk_reports_cloud_voices_without_exposing_the_key(self):
        with urllib.request.urlopen(self.url + '/api/desk') as response:
            raw = response.read()
        desk = json.loads(raw)
        self.assertTrue(desk['cloud_speech'])
        self.assertIn('hi-IN', desk['cloud_voices'])
        self.assertNotIn('as-IN', desk['cloud_voices'])
        self.assertNotIn(b'test-key', raw)

    def test_transcribe_route_uses_sarvam(self):
        result = self.post('/api/transcribe?call=' + self.call['id'], b'\0\0' * 16000, 'application/octet-stream')
        self.assertEqual(result, {'text': 'Parachute 500 ml ke 6 pack', 'language': 'hi-IN', 'engine': 'sarvam'})

    def test_local_english_recording_is_not_sent_to_sarvam(self):
        with mock.patch('app.transcribe', return_value='parachute five hundred ml six packs'):
            result = self.post('/api/transcribe?engine=local', b'\0\0' * 16000, 'application/octet-stream')
        self.assertEqual(result, {'text': 'parachute five hundred ml six packs', 'engine': 'pocketsphinx'})
        self.assertEqual(FakeSarvam.seen, [])

    def test_playback_route_returns_sarvam_audio(self):
        audio = self.post('/api/playback', {'call': self.call['id']})
        self.assertTrue(audio.startswith(b'RIFF'))
        self.assertEqual(FakeSarvam.seen[-1][0], '/text-to-speech')
        self.assertIn('Modern Kirana Store', json.loads(FakeSarvam.seen[-1][2])['text'])

    def test_sarvam_failure_is_a_clear_error_not_a_crash(self):
        FakeSarvam.status = 402
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post('/api/transcribe?call=' + self.call['id'], b'\0\0' * 16000, 'application/octet-stream')
        self.assertEqual(caught.exception.code, 502)
        self.assertIn('credits', json.loads(caught.exception.read())['error'])


if __name__ == '__main__':
    unittest.main()
