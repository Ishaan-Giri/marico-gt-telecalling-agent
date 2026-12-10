#!/usr/bin/env python3
"""Local General Trade call console."""
import argparse
import io
import itertools
import json
import mimetypes
import os
import random
import sys
import wave
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from tradecall.agent import Desk, Problem
from tradecall.data import Catalog, ROOT, connect, initialize, pack_json
from tradecall.languages import LOCALES
from tradecall import model, sarvam, voice_stream
from tradecall.voice import ASR, TTS, synthesize, transcribe


class Handler(BaseHTTPRequestHandler):
    def send(self,body,kind='application/json; charset=utf-8',status=200,download=None):
        if not isinstance(body,bytes):
            body=pack_json(body).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        if download:
            self.send_header('Content-Disposition',f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def send_pcm(self,chunks,rate):
        """Relay raw 16-bit mono audio as it arrives; the browser starts playing after about a second."""
        self.send_response(200)
        self.send_header('Content-Type',f'audio/L16; rate={rate}; channels=1')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        try:
            for chunk in chunks:
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError):
            pass  # the console moved on to a newer reply
        finally:
            close=getattr(chunks,'close',None)
            if close:
                close()

    def speak_streamed(self,text,language,locale):
        if sarvam.speaks(locale):
            try:
                audio=voice_stream.stream(text,locale)
                first=next(audio)  # fail before any header is sent, so a fallback is still possible
                return self.send_pcm(itertools.chain([first],audio),voice_stream.RATE)
            except (sarvam.SpeechError,StopIteration) as exc:
                print('Sarvam voice stream unavailable, using a whole reply:',exc,file=sys.stderr,flush=True)
            try:
                return self.send_wav_as_pcm(sarvam.synthesize(text,locale))
            except sarvam.SpeechError as exc:
                if not TTS:
                    raise Problem(str(exc),502)
                print('Sarvam voice unavailable, using eSpeak:',exc,file=sys.stderr,flush=True)
        return self.send_wav_as_pcm(synthesize(text,language))

    def send_wav_as_pcm(self,data):
        with wave.open(io.BytesIO(data)) as w:
            if w.getsampwidth()!=2 or w.getnchannels()!=1:
                raise Problem('Unsupported voice format.',502)
            return self.send_pcm([w.readframes(w.getnframes())],w.getframerate())

    def handle_request(self):
        url=urlparse(self.path)
        path=url.path
        q=parse_qs(url.query)
        desk=self.server.desk
        cat=desk.cat
        if self.command=='GET':
            if path in ('/','/app.js','/app.css','/favicon.svg','/business-case.pdf'):
                filename={'/':'index.html','/business-case.pdf':'business-case.pdf'}.get(path,path[1:])
                f=ROOT/('docs' if path=='/business-case.pdf' else 'web')/filename
                if not f.exists():
                    raise Problem('File unavailable.',404)
                return self.send(f.read_bytes(),mimetypes.guess_type(str(f))[0] or 'application/octet-stream')
            with connect(desk.path) as db:
                if path=='/api/desk':
                    retailers=[{**r,'blocked':desk.blocked(db,rid),'days_overdue':cat.due(rid)} for rid,r in cat.retailers.items()]
                    retailers.sort(key=lambda r:(r['blocked'],-r['days_overdue'],r['Retailer_ID']))
                    return self.send(dict(retailers=retailers,products=list(cat.products.values()),snapshot=cat.snapshot,
                                distributors=sorted({r['Distributor_ID'] for r in retailers}),languages=LOCALES,
                                local_speech=ASR,local_playback=bool(TTS),cloud_speech=sarvam.available(),
                                cloud_voices=[x for x in LOCALES.values() if sarvam.speaks(x)],orders=db.execute('SELECT count(*) FROM orders').fetchone()[0]))
                if path=='/api/stock':
                    return self.send(dict(db.execute('SELECT sku,units FROM stock WHERE distributor=?',(q.get('distributor',[''])[0],))))
                if path=='/api/scenarios':
                    return self.send(random.SystemRandom().sample(cat.scenarios,3))
                if path=='/api/orders':
                    return self.send([json.loads(r[0]) for r in db.execute('SELECT data FROM orders ORDER BY rowid DESC')])
                if path.startswith('/api/orders/'):
                    row=db.execute('SELECT data FROM orders WHERE id=?',(path.split('/')[-1],)).fetchone()
                    if not row:
                        raise Problem('Order not found.',404)
                    order=json.loads(row[0])
                    return self.send(json.dumps(order,ensure_ascii=False,indent=2).encode(),download=order['order_id']+'.json')
                if path=='/api/tasks':
                    return self.send([dict(r) for r in db.execute('SELECT t.*, c.retailer FROM tasks t JOIN calls c ON t.call_id=c.id ORDER BY t.id DESC')])
                if path.startswith('/api/calls/'):
                    s=desk.state(db,path.split('/')[-1])
                    return self.send(desk.view(db,s))
        else:
            origin=self.headers.get('Origin')
            if origin and urlparse(origin).netloc!=self.headers.get('Host'):
                raise Problem('Open the local application to use this endpoint.',403)
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<850000:
                raise Problem('Invalid request size.',413)
            body=self.rfile.read(n)
            if path=='/api/transcribe':
                if self.headers.get_content_type()!='application/octet-stream':
                    raise Problem('Expected 16 kHz mono PCM audio.')
                if len(body)<3200 or len(body)%2:
                    raise Problem('The recording was too short. Speak, then pause.')
                cid=q.get('call',[''])[0]
                # Local English (no call id, engine=local) must not be routed to Sarvam just because a key is set.
                if sarvam.available() and cid and q.get('engine',[''])[0]!='local':
                    with connect(desk.path) as db:
                        locale=LOCALES[desk.state(db,cid)['language']]
                    try:
                        text,lang=sarvam.transcribe(body,locale)
                    except sarvam.SpeechError as exc:
                        raise Problem(str(exc),502)
                    return self.send({'text':text,'language':lang,'engine':'sarvam'})
                return self.send({'text':transcribe(body),'engine':'pocketsphinx'})
            if self.headers.get_content_type()!='application/json':
                raise Problem('Expected application/json.',415)
            data=json.loads(body)
            if not isinstance(data,dict):
                raise Problem('Expected a JSON object.')
            if path=='/api/calls':
                return self.send(desk.start(data.get('retailer'),data.get('clock')),status=201)
            if path.startswith('/api/calls/') and path.endswith('/end'):
                return self.send(desk.hangup(path.split('/')[-2]))
            if path.startswith('/api/calls/') and path.endswith('/turn'):
                return self.send(desk.turn(path.split('/')[-2],data.get('text'),data.get('version'),data.get('token'),data.get('confidence')))
            if path=='/api/playback':
                with connect(desk.path) as db:
                    s=desk.state(db,data.get('call'))
                turn=s['transcript'][-1]
                locale=LOCALES[turn['language']]
                if data.get('stream'):
                    return self.speak_streamed(turn['text'],turn['language'],locale)
                if sarvam.speaks(locale):
                    try:
                        return self.send(sarvam.synthesize(turn['text'],locale),'audio/wav')
                    except sarvam.SpeechError as exc:
                        if not TTS:
                            raise Problem(str(exc),502)
                        print('Sarvam voice unavailable, using eSpeak:',exc,file=sys.stderr,flush=True)
                return self.send(synthesize(turn['text'],turn['language']),'audio/wav')
        raise Problem('Route not found.',404)

    def do_GET(self):
        try:
            self.handle_request()
        except Problem as exc:
            self.send({'error':str(exc)},status=exc.status)
        except (ValueError,TypeError,KeyError) as exc:
            self.send({'error':str(exc)},status=400)
        except (BrokenPipeError,ConnectionResetError):
            pass
        except Exception:
            import traceback
            traceback.print_exc()
            self.send({'error':'The request could not be completed.'},status=HTTPStatus.INTERNAL_SERVER_ERROR)
    do_POST=do_GET


def load_env(path):
    """Read KEY=value lines from a private .env file into the environment.

    A variable already set in the terminal wins. Returns the names loaded, never the values."""
    loaded=[]
    try:
        with open(path,encoding='utf-8') as f:
            lines=f.read().splitlines()
    except FileNotFoundError:
        return loaded
    for line in lines:
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        name,value=line.removeprefix('export ').split('=',1)
        name,value=name.strip(),value.strip()
        if len(value)>=2 and value[0]==value[-1] and value[0] in '"\'':
            value=value[1:-1]
        if not name.isidentifier() or not value or name in os.environ:
            continue
        os.environ[name]=value
        loaded.append(name)
    return loaded


def main():
    loaded=load_env(ROOT/'.env')
    if loaded:
        print('Loaded from .env: '+', '.join(loaded),flush=True)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=int(os.environ.get('PORT','8787')))
    parser.add_argument('--host',default=os.environ.get('HOST','127.0.0.1'),help='0.0.0.0 to serve on a hosting platform')
    parser.add_argument('--no-model',action='store_true',help='rules only: never consult the language model')
    parser.add_argument('--understanding',choices=('fallback','model-first'),default=os.environ.get('TRADECALL_UNDERSTANDING','fallback'),
                        help='fallback (default): the model reads only turns the rules cannot parse; model-first: it plans most turns')
    parser.add_argument('--llm',choices=('sarvam','gemini'),help='which hosted model reads turns (default: TRADECALL_LLM, else Sarvam if its key is set, else Gemini)')
    parser.add_argument('--db',default=os.environ.get('TRADECALL_DB',str(ROOT/'.runtime'/'desk.sqlite3')))
    args=parser.parse_args()
    if args.llm:
        os.environ['TRADECALL_LLM']=args.llm
    catalog=Catalog()
    initialize(args.db,catalog)
    with ThreadingHTTPServer((args.host,args.port),Handler) as server:
        use_model=model.available() and not args.no_model
        first=use_model and args.understanding=='model-first'
        server.desk=Desk(args.db,catalog,model.interpret if use_model else None,model.plan if first else None,
                         splitter=model.plan if use_model and not first else None)
        print(f'General Trade call desk: http://{"127.0.0.1" if args.host in ("0.0.0.0","") else args.host}:{server.server_port}',flush=True)
        print('Sarvam speech: '+('on (SARVAM_API_KEY is set)' if sarvam.available() else 'off (set SARVAM_API_KEY to enable)'),flush=True)
        print('Language model: '+(f'on ({model.name()}, model-first: it plans most turns; the rules validate)' if first
              else f'on ({model.name()}, for turns the rules cannot parse and turns that say several things at once)' if use_model else 'off (rules only)'),flush=True)
        voice_stream.warm()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=='__main__':
    main()
