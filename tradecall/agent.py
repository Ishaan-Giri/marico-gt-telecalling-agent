"""Transactional call orchestration. Only the review phase can create an order."""
import json
import re
import uuid
from decimal import Decimal

from .data import connect, label, now, pack_json
from .languages import LOCALES, TEXT
from .nlu import PACK, CONFIRM, INDEX, NO, YES, clean, contains, ground, normalize, quantity


class Problem(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


LANG_NAMES = {'हिंदी':'Hindi','हिन्दी':'Hindi','अंग्रेजी':'English','अंग्रेज़ी':'English','इंग्लिश':'English',
              'தமிழ்':'Tamil','తెలుగు':'Telugu','ગુજરાતી':'Gujarati','मराठी':'Marathi','ಕನ್ನಡ':'Kannada',
              'മലയാളം':'Malayalam','বাংলা':'Bengali','ଓଡ଼ିଆ':'Odia','অসমীয়া':'Assamese'}
LANG_NAMES.update({l.lower():l for l in LOCALES})


def language_in(text):
    for alias,lang in LANG_NAMES.items():
        if contains(text,alias):
            return lang
    # Let a complete English request switch a regional conversation without a menu.
    if len(re.findall(r"\b(?:i|we|please|want|send|would|like|can|you|what|is|price|need|give|me|the|make|it|order|packs)\b",text))>=3:
        return 'English'
    return None


def say(s,key,**values):
    return TEXT[s['language']][key].format(**values)


def amount(value):
    return f'{value:,.2f}'.removesuffix('.00')


def note(s,who,message):
    s['transcript'].append({'speaker':who,'text':message,'time':now(),'language':s['language']})


class Desk:
    def __init__(self, path, catalog):
        self.path = path
        self.cat = catalog

    def blocked(self, db, rid):
        return self.cat.retailers[rid]['Do_Not_Call_Flag']=='Yes' or bool(db.execute('SELECT 1 FROM suppressed WHERE retailer=?',(rid,)).fetchone())

    def start(self, rid, clock=None):
        if rid not in self.cat.retailers:
            raise Problem('Unknown retailer.')
        r = self.cat.retailers[rid]
        start,end = r['Preferred_Calling_Window'].split('-')
        clock = clock or start
        if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',clock) or not start<=clock<end:
            raise Problem(f'This outlet accepts calls from {start} to {end} IST.',409)
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            if self.blocked(db,rid):
                raise Problem('This retailer has opted out of calls.',409)
            s = dict(id=uuid.uuid4().hex,retailer=rid,language=r['Preferred_Language'],phase='identity',verified=False,
                     cart={},pending=[],offered=None,cross_seen=False,unclear=0,version=0,outcome=None,order=None,
                     transcript=[],scheduled_at=self.cat.snapshot+'T'+clock+':00+05:30',started_at=now())
            note(s,'agent',say(s,'greet',shop=r['Retailer_Name']))
            db.execute('INSERT INTO calls VALUES(?,?,?)',(s['id'],rid,pack_json(s)))
            return self.view(db,s)

    def state(self,db,cid):
        row=db.execute('SELECT data FROM calls WHERE id=?',(cid,)).fetchone()
        if not row:
            raise Problem('Call not found.',404)
        return json.loads(row[0])

    def hangup(self,cid):
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            s=self.state(db,cid)
            if not s['outcome']:
                self.close(db,s,'operator_ended','bye')
                note(s,'agent',say(s,'bye'))
                s['version']+=1
                db.execute('UPDATE calls SET data=? WHERE id=?',(pack_json(s),cid))
            return self.view(db,s)

    def stock(self,db,s,sku):
        d=self.cat.retailers[s['retailer']]['Distributor_ID']
        row = db.execute('SELECT units FROM stock WHERE distributor=? AND sku=?',(d,sku)).fetchone()
        return row[0] if row else 0

    def lines(self,s):
        result=[]
        for sku,qty in s['cart'].items():
            p=self.cat.products[sku]
            price=Decimal(p['Distributor_Billing_Price_INR'])
            result.append(dict(sku=sku,product=p['Product_Name'],pack=p['Pack_Size'],unit=p['Selling_Unit'],
                               quantity=qty,unit_price_inr=float(price),line_value_inr=float(price*qty)))
        return result

    def view(self,db,s):
        lines=self.lines(s)
        return {**s,'locale':LOCALES[s['language']],'lines':lines,'total':round(sum(x['line_value_inr'] for x in lines),2),
                'recommendations':self.cat.offers(db,s['retailer'])[:3] if s['verified'] and not s['outcome'] else []}

    def turn(self,cid,text,version,token,confidence=None):
        if not isinstance(text,str) or not 0<len(text.strip())<=1200:
            raise Problem('Enter a reply of 1 to 1,200 characters.')
        if not isinstance(token,str) or not 1<=len(token)<=100 or type(version) is not int:
            raise Problem('A turn token and integer version are required.')
        if confidence is not None and (type(confidence) not in (float,int) or not 0<=confidence<=1):
            raise Problem('Invalid recognition confidence.')
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            s=self.state(db,cid)
            prior=db.execute('SELECT result FROM requests WHERE call_id=? AND token=?',(cid,token)).fetchone()
            if prior:
                return json.loads(prior[0])
            if s['version']!=version or s['outcome']:
                raise Problem('Call has changed. Refresh the call before replying.',409)
            note(s,'retailer',text.strip())
            reply=self.respond(db,s,text.strip(),confidence)
            note(s,'agent',reply)
            s['version']+=1
            result=self.view(db,s)
            db.execute('UPDATE calls SET data=? WHERE id=?',(pack_json(s),cid))
            db.execute('INSERT INTO requests VALUES(?,?,?)',(cid,token,pack_json(result)))
            return result

    def close(self,db,s,kind,key,detail=None):
        s.update(phase='closed',outcome=kind,pending=[],offered=None)
        if detail is not None:
            db.execute('INSERT INTO tasks(call_id,kind,note,created) VALUES(?,?,?,?)',(s['id'],kind,detail,now()))
        if kind=='opt_out':
            db.execute('INSERT OR IGNORE INTO suppressed VALUES(?)',(s['retailer'],))
        return say(s,key)

    def unsure(self,db,s):
        s['unclear']+=1
        if s['unclear']>=3:
            return self.close(db,s,'human','human',s['transcript'][-1]['text'])
        return say(s,'repeat')

    def review(self,s):
        if not s['cart']:
            s.update(phase='shopping',pending=[],offered=None)
            return say(s,'empty')
        s.update(phase='review',pending=[],offered=None)
        lines=self.lines(s)
        items=', '.join(f"{x['product']} {x['pack']} × {x['quantity']} (₹{amount(x['line_value_inr'])})" for x in lines)
        return say(s,'summary',lines=items,total=amount(sum(x['line_value_inr'] for x in lines)))

    def validate(self,db,s,sku,qty):
        p=self.cat.products[sku]
        available=self.stock(db,s,sku)
        if available==0 or qty is not None and qty>available:
            msg=say(s,'stock',available=available,name=label(p))
            if not available:
                alt=next((k for k,v in self.cat.products.items() if k!=sku and v['Product_Name']==p['Product_Name'] and self.stock(db,s,k)>0),None)
                if alt:
                    msg+=' '+say(s,'alternative',name=label(self.cat.products[alt]))
                    s.update(phase='alternative',pending=[alt])
            return msg
        if qty is None or qty<int(p['MOQ_Units']):
            return say(s,'clarify')
        return None

    def commit(self,db,s):
        for sku,qty in s['cart'].items():
            msg=self.validate(db,s,sku,qty)
            if msg:
                s.update(phase='quantity',pending=[sku],offered=None)
                return msg
        rid=s['retailer']
        distributor=self.cat.retailers[rid]['Distributor_ID']
        lines=self.lines(s)
        oid='GT-'+s['id'][:12].upper()
        order=dict(schema_version='1.0',order_id=oid,call_id=s['id'],retailer_id=rid,distributor_id=distributor,
                   confirmed_at=now(),confirmation_status='confirmed',confirmation_text=s['transcript'][-1]['text'],
                   currency='INR',lines=lines,order_value_inr=round(sum(x['line_value_inr'] for x in lines),2),
                   source='simulated_telecall',oms_status='ready_for_export')
        for sku,qty in s['cart'].items():
            db.execute('UPDATE stock SET units=units-? WHERE distributor=? AND sku=?',(qty,distributor,sku))
        db.execute('INSERT INTO orders VALUES(?,?,?)',(oid,s['id'],pack_json(order)))
        s.update(phase='closed',outcome='ordered',order=order,pending=[],offered=None)
        return say(s,'placed',order=oid)

    def after_edit(self,db,s):
        s.update(pending=[],offered=None,unclear=0)
        if not s['cross_seen']:
            offers=self.cat.offers(db,s['retailer'],s['cart'])
            if offers:
                o=offers[0]
                s.update(phase='cross',offered=o,cross_seen=True,pending=[o['sku']])
                return say(s,'added')+' '+say(s,'trade' if o['trade_up'] else 'cross',qty=o['qty'],name=o['name'])
        return say(s,'added')+' '+self.review(s)

    def quote(self,db,s,sku):
        p=self.cat.products[sku]
        return say(s,'price',name=label(p),price=p['Distributor_Billing_Price_INR'],mrp=p['MRP_INR'],available=self.stock(db,s,sku))

    def respond(self,db,s,raw,confidence):
        t=clean(raw)
        # Treat uncertain speech as untrusted, even if its transcript sounds affirmative.
        if confidence is not None and confidence<0.65:
            return self.unsure(db,s)
        lang=language_in(t)
        if lang:
            s['language']=lang
        intent=INDEX.predict(t)
        if self.blocked(db,s['retailer']):
            return self.close(db,s,'opt_out','stop')
        if intent in ('stop','wrong','callback','complaint','human','insight','decline'):
            kind,key={'stop':('opt_out','stop'),'wrong':('wrong_contact','wrong'),'decline':('declined','bye')}.get(intent,(intent,intent))
            return self.close(db,s,kind,key,raw if intent in ('callback','complaint','human','insight') else None)
        if intent=='repeat':
            return self.unsure(db,s)
        yes=t in YES or t in CONFIRM
        no=t in NO
        explicit_lang=any(contains(t,a) for a in LANG_NAMES)
        if s['phase']=='identity':
            if no:
                return self.close(db,s,'declined','bye')
            if t not in YES and not re.fullmatch(r"yes[, ]+(?:i am|this is|i'm|speaking|i have time|now is fine|go ahead|that.s right).*",t):
                return say(s,'verify',shop=self.cat.retailers[s['retailer']]['Retailer_Name'])
            s.update(verified=True,phase='shopping',unclear=0)
            offers=self.cat.offers(db,s['retailer'])
            if offers:
                o=offers[0]
                s.update(phase='suggestion',offered=o,pending=[o['sku']])
                return say(s,'history',**o)
            return say(s,'need')
        if intent=='discount':
            s.update(phase='shopping',pending=[],offered=None)
            return say(s,'discount')
        if intent=='summary':
            return self.review(s)
        if explicit_lang and not any(contains(t,b) for b in ('parachute','saffola','order','livon','nihar','पैराशूट','सफोला')):
            if s['cart']:
                return say(s,'switched')+' '+self.review(s)
            if s['offered']:
                return say(s,'switched')+' '+say(s,'history',**s['offered'])
            return say(s,'switched')+' '+say(s,'need')
        phase=s['phase']
        if yes:
            s['unclear']=0
            if phase=='review':
                return self.commit(db,s)
            if phase in ('suggestion','cross') and s['offered']:
                o=s['offered']
                err=self.validate(db,s,o['sku'],o['qty'])
                if err:
                    return err
                if o.get('trade_up'):
                    s['cart'].pop('P002',None)
                s['cart'][o['sku']]=o['qty']
                return self.after_edit(db,s)
            if phase=='alternative':
                s['phase']='quantity'
                sku=s['pending'][0]
                return self.quote(db,s,sku)+' '+say(s,'quantity',name=label(self.cat.products[sku]))
            return self.review(s) if s['cart'] else say(s,'need')
        if no:
            if phase=='cross':
                return self.review(s)
            s.update(phase='shopping',offered=None,pending=[])
            return say(s,'need')
        if re.search(r"\b(don't|do not|not yet|not now|cancel|hold on)\b|मत करो|मत करिए",t):
            s.update(phase='shopping',offered=None,pending=[])
            return say(s,'need')
        if intent=='uncertain':
            s['phase']='quantity'
            return say(s,'clarify')
        norm=normalize(raw)
        parts=re.split(r'\s+(?:and|aur|और|आणि|এবং|மற்றும்|અને|మరియు|ಮತ್ತು|കൂടാതെ|ଏବଂ|আৰু)\s+|\s*;\s*',norm)
        prior=s['pending'] or (list(s['cart']) if phase in ('review','cross') else [])
        # In corrections, part-of-order context takes precedence over an optional offer.
        if re.search(r'\b(?:make it|change|instead|actually|correct|revise)\b|बदल',t) and s['cart']:
            prior=list(s['cart'])
        if len(parts)>1 and (intent or any(not re.search(r'\d',p) for p in parts)):
            s.update(phase='shopping',offered=None,pending=[])
            return say(s,'multi')
        staged={}
        for part in parts:
            ids,remainder,named=ground(part,self.cat.products,prior)
            if phase=='disambiguate' and named:
                narrowed = [k for k in ids if k in prior]
                if narrowed:
                    ids = narrowed
            if not ids:
                if named or re.search(r'\bp\s*\d+\b',part):
                    s.update(phase='shopping',pending=[],offered=None)
                    return say(s,'multi')
                return self.unsure(db,s)
            if intent=='packs':
                return say(s,'options',items=', '.join(label(self.cat.products[k]) for k in ids if self.stock(db,s,k)>0) or '0')
            if len(ids)>1:
                s.update(phase='disambiguate',pending=ids,offered=None)
                return say(s,'ambiguous',items=', '.join(label(self.cat.products[k]) for k in ids))
            sku=ids[0]
            p=self.cat.products[sku]
            if intent in ('price','stock'):
                # A "yes" to a product question must never confirm an earlier read-back.
                s.update(phase='quantity',pending=[sku],offered=None)
                return self.quote(db,s,sku)
            if intent=='remove':
                if sku in s['cart']:
                    del s['cart'][sku]
                    return say(s,'removed',name=label(p))+' '+self.review(s)
                return self.review(s)
            if re.search(r'\b(box(?:es)?|cartons?|cases?|crate[s]?)\b',part):
                s.update(phase='quantity',pending=[sku],offered=None)
                return say(s,'boxes')
            if not named:
                # An unseen product name must never inherit a previously mentioned SKU.
                allowable = set('yes okay ok please send give me i we want need take make change it that the to actually from instead revised revise quantity only just of units unit pieces piece packs pack bottles bottle sachets more add another kar do de dijiye dena bhej'.split())
                leftovers = set(re.findall('[a-z]+',remainder)) - allowable
                if leftovers or (not re.search(r'\d',remainder) and phase not in ('disambiguate','quantity')):
                    return self.unsure(db,s)
            correction = re.search(r'\bfrom\s+\d+\s+to\s+(\d+)\b',remainder)
            if correction:
                remainder = remainder[:correction.start()] + correction[1] + remainder[correction.end():]
            qty=quantity(remainder)
            volume = PACK.search(remainder)
            if volume:
                pack_size, unit=p['Pack_Size'].split()
                if qty is None or unit!=volume[2] or qty%Decimal(pack_size):
                    qty=None
                else:
                    qty=int(qty/Decimal(pack_size))
            if re.search(r'\b(more|extra|another)\b',remainder):
                qty=None  # Ask for the desired total to avoid applying a delta twice.
            if len(parts)>1 and qty is None:
                s.update(phase='shopping',pending=[],offered=None)
                return say(s,'multi')
            s.update(phase='quantity',pending=[sku],offered=None)
            if re.search(r"\b(i have|we have|on hand|left in my|remaining at|in my shop|stock is|running low)\b|स्टॉक कम",t):
                return say(s,'quantity',name=label(p))
            err=self.validate(db,s,sku,qty)
            if err:
                return say(s,'quantity',name=label(p)) if qty is None and self.stock(db,s,sku)>0 and not re.search(r'\d',remainder) else err
            staged[sku]=qty
            prior=[k for k,v in self.cat.products.items() if v['Product_Name']==p['Product_Name']]
        s['cart'].update(staged)
        return self.after_edit(db,s)
