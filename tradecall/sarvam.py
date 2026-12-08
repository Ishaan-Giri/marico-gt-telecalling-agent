"""Optional Sarvam AI speech: speech-to-text (Saaras) and text-to-speech (Bulbul).

Enabled only when SARVAM_API_KEY is set in the environment. The key is read from the
environment on each request and never stored, logged or sent to the browser.
Without a key the app keeps using Chrome's speech services and eSpeak NG.

Optional overrides: SARVAM_STT_MODEL (default saaras:v4), SARVAM_STT_MODE (transcribe),
SARVAM_STT_LANGUAGE (default: auto-detect, so a Hindi call still hears an English switch),
SARVAM_TTS_MODEL (bulbul:v3), SARVAM_SPEAKER (priya), SARVAM_PACE (1.0).
"""
import base64
import io
import json
import os
import re
import urllib.error
import urllib.request
import uuid
import wave

API = 'https://api.sarvam.ai'
# Sarvam writes Odia as od-IN; the workbook locale list uses or-IN.
CODES = {'or-IN': 'od-IN'}
TTS_LANGUAGES = {'bn-IN', 'en-IN', 'gu-IN', 'hi-IN', 'kn-IN', 'ml-IN', 'mr-IN', 'od-IN', 'pa-IN', 'ta-IN', 'te-IN'}
# Brand names Sarvam should spell as written, not transliterate or mishear.
KEYTERMS = ['Marico', 'Parachute', 'Parachute Advansed', 'Saffola', 'Saffola Gold', 'Saffola Active', 'Saffola Oats',
            'Livon', 'Set Wet', 'Nihar', 'Nihar Naturals', 'Aloe Vera', 'Jasmine']


class SpeechError(Exception):
    """Sarvam could not serve the request; callers fall back to the free path."""


def key():
    return os.environ.get('SARVAM_API_KEY', '').strip()


def available():
    return bool(key())


def code(locale):
    return CODES.get(locale, locale)


def speaks(locale):
    return available() and code(locale) in TTS_LANGUAGES


def _post(path, body, content_type, timeout=20):
    request = urllib.request.Request(API + path, data=body, method='POST',
                                     headers={'api-subscription-key': key(), 'Content-Type': content_type})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get('error', {}).get('message', '')
        except Exception:
            message = ''
        hint = {401: 'The API key was rejected.', 403: 'The API key was rejected.',
                402: 'Sarvam credits are used up.', 429: 'Sarvam rate limit reached.'}.get(exc.code, '')
        raise SpeechError(f'Sarvam returned {exc.code}. {hint} {message}'.strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SpeechError(f'Sarvam could not be reached ({exc}).') from None


def pcm_to_wav(pcm, rate=16000):
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', ''))
        wav.writeframes(pcm)
    return out.getvalue()


def only_brands(text):
    """True when a transcript is nothing but brand names ("Set Wet.", "Parachute")."""
    words = re.sub(r'[^\w\s]', ' ', text.casefold()).split()
    brands = {w for term in KEYTERMS for w in term.casefold().split()}
    return bool(words) and all(w in brands for w in words)


def transcribe(pcm, locale):
    """16 kHz mono 16-bit PCM -> (transcript, detected language code or None).

    Brand names are sent as key terms so Sarvam spells them right. On near-silent audio
    the same prompt makes Sarvam invent one (1.5 s of silence came back as "Set Wet."),
    so a brand-only transcript is checked again without key terms and dropped if empty."""
    text, lang = _transcribe(pcm, locale, KEYTERMS)
    if only_brands(text) and not _transcribe(pcm, locale, None)[0]:
        return '', lang
    return text, lang


def _transcribe(pcm, locale, keyterms):
    if not available():
        raise SpeechError('SARVAM_API_KEY is not set.')
    fields = {
        'model': os.environ.get('SARVAM_STT_MODEL', 'saaras:v4'),
        'mode': os.environ.get('SARVAM_STT_MODE', 'transcribe'),
        'language_code': os.environ.get('SARVAM_STT_LANGUAGE', 'unknown'),
    }
    if keyterms:
        fields['keyterms'] = json.dumps(keyterms)
    if fields['language_code'] == 'call':
        fields['language_code'] = code(locale)
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="turn.wav"\r\n'
                 f'Content-Type: audio/wav\r\n\r\n'.encode() + pcm_to_wav(pcm) + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    result = _post('/speech-to-text', b''.join(parts), f'multipart/form-data; boundary={boundary}')
    return (result.get('transcript') or '').strip(), result.get('language_code')


def synthesize(text, locale):
    """Reply text -> WAV bytes in a Sarvam voice."""
    if not speaks(locale):
        raise SpeechError('Sarvam voice is not available for this language.')
    body = {
        'text': text[:2500],
        'language_code': code(locale),
        'model': os.environ.get('SARVAM_TTS_MODEL', 'bulbul:v3'),
        'speaker': os.environ.get('SARVAM_SPEAKER', 'priya'),
        'pace': float(os.environ.get('SARVAM_PACE', '1.0')),
        'speech_sample_rate': 22050,
        'output_audio_codec': 'wav',
    }
    result = _post('/text-to-speech', json.dumps(body).encode(), 'application/json')
    clips = [base64.b64decode(x) for x in result.get('audios') or []]
    if not clips:
        raise SpeechError('Sarvam returned no audio.')
    if len(clips) == 1:
        return clips[0]
    # Join several WAV clips into one file.
    frames, params = [], None
    for clip in clips:
        with wave.open(io.BytesIO(clip)) as wav:
            params = params or wav.getparams()
            frames.append(wav.readframes(wav.getnframes()))
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setparams(params)
        wav.writeframes(b''.join(frames))
    return out.getvalue()
