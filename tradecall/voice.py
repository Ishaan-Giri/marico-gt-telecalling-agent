"""Optional local speech services. Audio is processed in memory."""
import ctypes as C
import ctypes.util
import importlib.util
import io
import sys
import threading
import wave

from .data import ROOT
from .languages import LOCALES

local = ROOT / '.runtime' / 'voice'
if local.is_dir():
    sys.path.append(str(local))
TTS = ctypes.util.find_library('espeak-ng')
ASR = bool(importlib.util.find_spec('pocketsphinx'))
tts_lock = threading.Lock()
asr_lock = threading.Lock()
decoder = None
engine = None
sample_rate = 0


def synthesize(message, lang):
    global engine, sample_rate
    if not TTS:
        raise ValueError('Local speech playback is unavailable on this system.')
    with tts_lock:
        if engine is None:
            engine = C.CDLL(TTS)
            sample_rate = engine.espeak_Initialize(2, 0, None, 0)  # synchronous retrieval
        lib = engine
        buffers = []
        callback_type = C.CFUNCTYPE(C.c_int, C.POINTER(C.c_short), C.c_int, C.c_void_p)

        @callback_type
        def receive(data, samples, events):
            if data and samples:
                buffers.append(C.string_at(data, samples*2))
            return 0

        lib.espeak_SetSynthCallback(receive)
        voice = LOCALES[lang].split('-')[0].encode()
        if lib.espeak_SetVoiceByName(voice) != 0:
            raise ValueError('Local voice for this language is unavailable.')
        lib.espeak_SetParameter(1, 155, 0)
        encoded = message.encode('utf8')+b'\0'
        lib.espeak_Synth.argtypes = [C.c_char_p,C.c_size_t,C.c_uint,C.c_int,C.c_uint,C.c_uint,C.c_void_p,C.c_void_p]
        lib.espeak_Synth(encoded,len(encoded),0,1,0,1,None,None)
        out=io.BytesIO()
        with wave.open(out,'wb') as wav:
            wav.setparams((1,2,sample_rate,0,'NONE',''))
            wav.writeframes(b''.join(buffers))
        return out.getvalue()


def transcribe(pcm):
    global decoder
    if not ASR:
        raise ValueError('Install the optional English voice dependency first.')
    if len(pcm)<1600 or len(pcm)%2 or len(pcm)>16000*2*25:
        raise ValueError('Record between a short phrase and 25 seconds of mono audio.')
    with asr_lock:
        if decoder is None:
            from pocketsphinx import Decoder
            model = Decoder(samprate=16000,loglevel='ERROR')
            for word, phones in {'saffola':'S AH F OW L AH','livon':'L IH V AA N','nihar':'N IY HH AA R','masala':'M AH S AA L AH'}.items():
                if not model.lookup_word(word):
                    model.add_word(word, phones)
            model.add_jsgf_string('trade', (ROOT/'tradecall'/'english.gram').read_text())
            model.activate_search('trade')
            decoder = model
        decoder.start_utt()
        try:
            decoder.process_raw(pcm,False,True)
        finally:
            decoder.end_utt()
        hyp = decoder.hyp()
        return hyp.hypstr.strip() if hyp else ''
