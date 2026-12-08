#!/usr/bin/env python3
"""Local General Trade call console."""
import argparse
import json
import mimetypes
import os
import random
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from tradecall.agent import Desk, Problem
from tradecall.data import Catalog, ROOT, connect, initialize, pack_json
from tradecall.languages import LOCALES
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
                                local_speech=ASR,local_playback=bool(TTS),orders=db.execute('SELECT count(*) FROM orders').fetchone()[0]))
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
                return self.send({'text':transcribe(body)})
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--db',default=os.environ.get('TRADECALL_DB',str(ROOT/'.runtime'/'desk.sqlite3')))
    args=parser.parse_args()
    catalog=Catalog()
    initialize(args.db,catalog)
    with ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:
        server.desk=Desk(args.db,catalog)
        print(f'General Trade call desk: http://127.0.0.1:{server.server_port}',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=='__main__':
    main()
