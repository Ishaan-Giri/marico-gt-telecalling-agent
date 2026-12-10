"""Transactional call orchestration. Only the review phase can create an order."""
import copy
import json
import re
import time
import uuid
from decimal import Decimal

from .data import connect, label, now, pack_json
from .languages import LOCALES, TEXT
from .nlu import LARGE, PACK, SMALL, CONFIRM, INDEX, NO, NO_CALL, SAME, TERMS, WHEN, YES, asks_callback, clean, complaint_like, contains, ground, normalize, quantity, volume


class Consult(Exception):
    """Raised inside the turn's transaction so the model is asked after the lock is released."""
    def __init__(self, context, first=False):
        self.context = context
        self.first = first  # model-first planning, rather than the fallback after the rules gave up


class Problem(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


LANG_NAMES = {'हिंदी':'Hindi','हिन्दी':'Hindi','अंग्रेजी':'English','अंग्रेज़ी':'English','इंग्लिश':'English',
              'தமிழ்':'Tamil','తెలుగు':'Telugu','ગુજરાતી':'Gujarati','मराठी':'Marathi','ಕನ್ನಡ':'Kannada',
              'മലയാളം':'Malayalam','বাংলা':'Bengali','ଓଡ଼ିଆ':'Odia','অসমীয়া':'Assamese'}
LANG_NAMES.update({l.lower():l for l in LOCALES})


QUESTIONS = ('price','stock')
BOX = re.compile(r'\b(box(?:es)?|cartons?|cases?|crates?)\b')
ENGLISH = re.compile(r"\b(?:i|we|please|want|send|would|like|can|you|what|is|price|need|give|me|the|make|it|order|packs"
                     r"|same|as|last|time|have|for|today|my|this|that|how|much|all|thanks|not|are|was|of|and|to)\b")
# Romanised Hindi words: a sentence with these is Hinglish, which keeps the Hindi call language.
HINGLISH = re.compile(r"\b(?:haan|han|hai|hain|kar|karo|kardo|bhej|bhejo|bhejdo|dena|dijiye|nahi|nahin|ke|ka|ki|ko|ji"
                      r"|chahiye|aur|mein|hoon|hu|tha|thi|wala|wali|baat|kya|kitna|kitne|achha|accha|theek|thik|bhai|abhi|kal)\b")


def language_in(text):
    """A language the retailer names explicitly ("Speak English", "हिंदी में बोलिए")."""
    for alias,lang in LANG_NAMES.items():
        if contains(text,alias):
            return lang
    return None


def english_turn(text):
    """A whole sentence in English. Retailers mix in English words, so one such turn is not a preference."""
    lower=text.lower()
    return not re.search(r'[^\x00-\x7f₹’]',text) and not HINGLISH.search(lower) and len(ENGLISH.findall(lower))>=3


def say(s,key,**values):
    text=TEXT[s['language']][key].format(**values)
    return re.sub(r'(?<![\d.,])1 packs\b','1 pack',text) if s['language']=='English' else text


def speak_lines(s,items,priced=True):
    """Order lines as speech: "Parachute Coconut Oil 500 ml के 20 पैक, कीमत ₹2,960", never "500 ml × 20".
    Each line is its own sentence so text-to-speech pauses between a line, its price and the next line."""
    stop='। ' if s['language'] in ('Hindi','Bengali','Odia','Assamese') else '. '
    key='line' if priced else 'packs'
    return stop.join(say(s,key,name=name,qty=qty,value=value) for name,qty,value in items)


UNITS=r'(?:\s+(?:packs?|pieces?|units?|bottles?|packets?|pcs|पैक|पीस|बोतल|पैकेट))?'
# A number the retailer turns down without giving another: English puts the negation first, Hindi after.
REJECTED=re.compile(rf"(?:not|nahi|nahin|no|नहीं|नही|(?:i )?(?:don't|do not|dont) want)\s+(\d+){UNITS}(?:\s+(?:chahiye|चाहिए))?"
                    rf"|(\d+){UNITS}\s+(?:nahi|nahin|नहीं|नही)(?:\s+(?:chahiye|चाहिए))?")


# "Place the order" said with more words: "haan sahi hai, laga do order", "theek hai, order book kar do".
GO_AHEAD=re.compile(r"\b(?:laga|lagao|lagado|lagwa|kar|karo|kardo|kijiye|kariye|bhej|bhejo|bhejdo|book|place|final|finalise|finalize|proceed|done)\b"
                    r"|लगा|लगाओ|लगाइए|कर\s*दो|कर\s*दीजिए|करो|भेज|बुक|फाइनल|पक्का")
# The only words an explicit go-ahead may contain. An allowlist, not a blocklist: "I will confirm once the
# owner approves", "okay, let me check with my partner first" and "yes, I have a complaint" each carry a
# word that is not approval, so none of them places an order.
APPROVAL=set(' '.join(YES+CONFIRM).split())|set("""
yes yeah yep ok okay sure fine alright all right correct that's thats that is it its it's this the my order please
place go ahead confirm confirmed book proceed done perfect good great absolutely exactly sir madam and
thank thanks now
haan han haa haanji hanji ji sahi hai theek thik bilkul accha acha achha achcha laga lagao lagado do dijiye kar karo
kardo kariye kijiye pakka final yahi ye yeh wala wali sab ekdam chalo chaliye abhi aap de dedo bhej bhejo bhejdo ka
ki ko ho gaya karwa karwado dhanyavad shukriya
हाँ हां जी सही है ठीक बिल्कुल अच्छा ओके यस ऑर्डर लगा लगाओ लगाइए दो दीजिए कर करो करें कीजिए पक्का फाइनल यही ये यह
वाला सब एकदम चलो चलिए अभी आप दे भेज भेजो भेजिए कन्फर्म प्लेस बुक का की को हो धन्यवाद शुक्रिया""".split())
# The retailer puts the decision off: someone else must approve, or they need a moment.
DEFER=re.compile(r"\b(?:owner|partner|boss|malik|maalik|seth|sethji|papa|bhaiya|manager|check|ask|consult|discuss|approves?|approval|"
                 r"think|soch|sochna|puch|puchh|pooch|poochh|puchta|puchhta|poochta|puchke|puchhke|poochke|batata|bataunga|"
                 r"bata\s+dunga|wait|ruko|rukiye|ruk|hold)\b|let me|one minute|ek minute|ek min|"
                 r"मालिक|पार्टनर|सेठ|पापा|भैया|पूछ|सोच|बताता|बताऊँगा|बताऊंगा|बता दूँगा|बता दूंगा|रुको|रुकिए|रुकें|रुक|एक मिनट")


# "Mera order kya hai?", "what's my order": read the draft back. Kept out of the phrase index on purpose.
ORDER_QUERY=re.compile(r"(?:mera|mere|my|मेरा|मेरे)\s+(?:order|ऑर्डर)\b.*(?:kya|क्या|what)|what(?:'s|s| is| did i)\s+(?:my\s+)?order"
                       r"|read (?:my|the) order|(?:order|ऑर्डर)\s+(?:kya|क्या|batao|bataiye|बताओ|बताइए|बता\s+दो)")


# A question about confirming is not a confirmation: "Can you confirm", "Can I confirm", "Confirm?".
# Speech transcripts often drop the "?", so the opening words count as much as the mark.
QUESTION_FORM=re.compile(r"\?|^\s*(?:can|could|shall|should|will|would|may|do|does|did|is|are|am|kya|क्या)\b",re.I)


# "This is not Modern Kirana Store", "main dusra trader hoon": the listener is not the outlet, whatever else they say.
NOT_THIS_SHOP=re.compile(r"\b(?:not (?:the|a|this|that|my)? ?(?:shop|store|outlet|owner)|wrong (?:shop|store|number|person)|"
                         r"different (?:shop|store|person)|another (?:shop|store)|"
                         r"(?:dusr[aei]|doosr[aei]) (?:trader|dukaan|dukan|dukaandar|shop|store|aadmi|banda|number)|"
                         r"galat (?:number|dukaan|dukan|shop|jagah|aadmi))\b"
                         r"|दूसर[ाीे] (?:ट्रेडर|दुकान|दुकानदार|स्टोर|आदमी|नंबर)|गलत (?:नंबर|दुकान|जगह|आदमी)")
NEGATION=re.compile(r"\b(?:not|isn't|isnt|aren't|nahi|nahin|nai)\b|नहीं|नही")


DEVANAGARI={'क':'k','ख':'k','ग':'g','घ':'g','च':'c','छ':'c','ज':'j','झ':'j','ट':'t','ठ':'t','ड':'d','ढ':'d','ण':'n','त':'t','थ':'t','द':'d','ध':'d','न':'n','प':'p','फ':'f','ब':'b','भ':'b','म':'m','य':'y','र':'r','ल':'l','व':'v','श':'s','ष':'s','स':'s','ह':'h'}
# Words many outlet names share: on their own they do not name this outlet.
# The listener may not be the outlet, even after "yes": "I work next door", "the shop opposite", "padosi hoon",
# "shayad". Such a turn gets one direct question before anything about the outlet is said.
UNSURE_WHO=re.compile(r"\b(?:next ?door|neighbou?rs?|opposite|across the (?:road|street)|beside|adjacent|nearby (?:shop|store)|"
                      r"(?:shop|store) (?:near|next to)|not sure|maybe|i think so|i guess|"
                      r"bagal|baaju|baju|padosi|padosan|pados|saamne|samne|dusri dukaa?n|doosri dukaa?n|shayad|pata nahi?n?|pakka nahi?n?)\b"
                      r"|बगल|बाजू|पड़ोस|पड़ोसी|पडोस|पडोसी|सामने|दूसरी दुकान|शायद|पता नहीं|पक्का नहीं")
GENERIC_SHOP={'store','stores','shop','general','kirana','traders','mart','provision','provisions','daily','needs','agency','super','new','city','national','sri'}
LATIN=[('x','ks'),('sh','s'),('ch','c'),('th','t'),('dh','d'),('bh','b'),('kh','k'),('gh','g'),('ph','f'),('w','v'),('z','j'),('q','k')]
ANOTHER_SHOP=re.compile(r"^(?:no|nahi|nahin|ji nahi|नहीं|जी नहीं)\b[\s,.]*(?:this is|it's|it is|ye|yeh|यह|ये)\s+(.+)")
SHOP_WORD=re.compile(r"\b(?:store|stores|shop|medical|general|kirana|traders|agency|mart|provisions?|dukaan|dukan)\b"
                     r"|दुकान|स्टोर|मेडिकल|किराना|ट्रेडर्स|एजेंसी|मार्ट|प्रोविजन")


def skeleton(word):
    """Consonants only, so "मॉडर्न" and "Modern", "महालक्ष्मी" and "Mahalaxmi" compare equal."""
    if re.search('[\u0900-\u097f]',word):
        return ''.join(DEVANAGARI.get(c,'') for c in word).replace('h','')
    word=word.lower()
    for a,b in LATIN:
        word=word.replace(a,b)
    return re.sub('[aeiouyh]','',word)


def denies_shop(t,shop):
    """An explicit denial that this is the named outlet, even after "yes, I can hear you"."""
    if NOT_THIS_SHOP.search(t):
        return True
    distinct=[w for w in re.findall(r'[a-z0-9]+',shop.lower()) if w not in GENERIC_SHOP]
    # A short name ("Om", "Sai") must be said as written; a longer one may be in Devanagari ("मॉडर्न").
    names={w for w in distinct if len(skeleton(w))<3} | {skeleton(w) for w in distinct if len(skeleton(w))>=3}
    other=ANOTHER_SHOP.search(t)
    if other and SHOP_WORD.search(other[1]) and not ({skeleton(w) for w in re.findall(r'[a-z0-9]+|[\u0900-\u097f]+',other[1])}
                                                     | set(re.findall(r'[a-z0-9]+',other[1]))) & names:
        return True  # "No, this is Sharma Medical"
    # The negation must be about the name: "haan Mahalaxmi Mart, maal nahi aaya" affirms the outlet.
    for clause in re.split(r'\s*[,.;!?।]\s*|\s+(?:but|lekin|par|magar|लेकिन|पर|मगर)\s+',t):
        words=re.findall(r'[a-z0-9]+|[\u0900-\u097f]+',clause)
        said=set(words) | {skeleton(w) for w in words if len(skeleton(w))>=3}
        if NEGATION.search(clause) and names & said:
            return True
    return False


# What is on the retailer's shelf, not what to send: "I only have 4 packs left", "4 parachute bache hain".
SHELF=re.compile(r"\b(?:left|remaining|in stock|on (?:the |my )?shelf|bache|bacha|bachi|baki|baaki|pade|pada|padi|"
                 r"only have|i have|we have|i've got|got only|mere paas|hamare paas|humare paas|stock (?:mein|me|hai))\b"
                 r"|बचे|बचा|बची|बाकी|पड़े|पड़ा|मेरे पास|हमारे पास|स्टॉक में")
SHELF_END=re.compile(r"\b(?:left|remaining|bache hain|bacha hai|bachi hai|baki hai|baaki hai|pade hain)\b|बचे हैं|बचा है|बची है|बाकी है|पड़े हैं")
LINKS=('of','ka','ke','ki','का','के','की','wala','wale','wali')


def rejected_number(norm):
    """"Not 7 packs", "not 7 packs of Parachute 500 ml", "parachute 7 nahi": a number turned down, none given."""
    m=REJECTED.fullmatch(norm)
    if m:
        return m
    bare=' '.join(w for w in PACK.sub(' ',norm).split() if w not in TERMS and w not in LINKS)
    return REJECTED.fullmatch(bare) if bare!=norm else None


# A reply that leans to yes with words around it ("haan kar do, jaldi bhejna", "mera order confirm kar do aur
# bhej do"). Not an approval of the read-back by itself: the agent asks one short yes/no question.
APPROVE_WORD=re.compile(r"\b(?:confirm|confirmed|pakka|place|book|final|go ahead|proceed|laga ?do|lagao)\b|कन्फर्म|पक्का|प्लेस|बुक|फाइनल|लगा ?दो")
NOTHING_MORE=re.compile(r"\b(?:kuch nahi chahiye|aur kuch nahi|kuch nahi|nothing else|nothing more|that's all|bas)\b|कुछ नहीं चाहिए|और कुछ नहीं|कुछ नहीं|बस")
STOPPER=re.compile(r"\b(?:no|not|nahi|nahin|na|mat|don'?t|cancel|wait|ruko|hold|change|badal|remove|hata|kitna|kitne|kya|kaun|"
                   r"what|how|which|price|rate|total)\b|नहीं|नही|मत|कैंसिल|रुको|बदल|हटा|कितना|कितने|क्या|कौन")


def leans_yes(raw):
    t=NOTHING_MORE.sub(' ',clean(raw))
    words=words_of(t)
    opens=bool(words) and (words[0] in YES or ' '.join(words[:2]) in YES)
    norm=normalize(raw)
    return (opens or bool(APPROVE_WORD.search(t))) and not STOPPER.search(t) and not re.search(r'\d',norm) \
        and not set(re.findall('[a-z]+',norm))&TERMS and not defers(raw) and not QUESTION_FORM.search(raw)


def words_of(t):
    return [w for w in (x.strip(".,!?।;:'\"") for x in t.split()) if w]


GO_ON=re.compile(r"\b(?:bolo|boliye|boliyе|bataiye|batao|batayiye|go ahead|tell me|kya chahiye|kya kaam)\b|बोलो|बोलिए|बोलिये|बताइए|बताओ|क्या चाहिए|क्या काम")
TALK_NOW=re.compile(r"\b(?:abhi|now)\s+(?:hi\s+)?(?:baat|bolo|boliye|batao|bataiye|talk|is fine)|\bbaat kar (?:lo|lijiye|lete)|\bgo ahead\b|"
                    r"अभी\s+(?:ही\s+)?(?:बात|बोलो|बोलिए|बताओ|बताइए)|बात कर (?:लो|लीजिए|लेते)")
ALL_DONE=re.compile(r"\b(?:bas itna hi|bas itna|bas yahi|that's all|that is all|that's it|nothing else)\b|बस इतना ही|बस इतना|बस यही")
THATS_ALL=re.compile(r"(?:(?:nahi|nahin|nahi ji|no|nope|नहीं|ji|जी|bhai|thanks|thank you)\s+)*(?:bas|बस|that's all|that is all|nothing else)(?:\s+(?:itna|इतना|itta))?(?:\s+(?:hi|ही))?(?:\s+(?:ji|जी|bhai|chahiye|चाहिए))*")
ASK_ME=re.compile(r"\b(?:aap|ap|tum|you)\s+(?:hi\s+|khud\s+)?(?:bata|batao|bataiye|batayiye|bata do|suggest|recommend|decide|dekh)|"
                  r"\b(?:what|kya)\s+(?:should|do you)\s+(?:i|we)?\s*(?:order|take|suggest|recommend)|\b(?:suggest|recommend)\s+(?:something|karo|kijiye|kar do)|"
                  r"\bkya\s+(?:bhej(?:na|u|oon|un)|lu|loon|mangau|mangwaun)\b|आप\s+(?:ही\s+)?बता|आप\s+ही\s+देख|क्या\s+(?:भेजूँ|भेजना|लूँ|मँगवाऊँ)")
HOLD_BACK=re.compile(r"\b(?:nahi|nahin|nhi|no|not|mat|ruko|ruk|wait|hold|cancel|change|badal|badlo|kam|zyada|more|less|instead|jagah)\b|नहीं|नही|मत|रुको|रुकिए|बदल|कम|ज़्यादा|जगह")


def confirms_read_back(raw):
    """An explicit go-ahead with extra words, as in the brief's "Haan, confirm kar dijiye".

    The brief and workbook require explicit confirmation after a read-back, not a single word. A turn
    counts only if every word in it is approval vocabulary and it contains a yes or confirm phrase (or
    "order" with a go-ahead verb). Anything else, however short, keeps the draft open and is asked about."""
    t=clean(raw)
    words=words_of(t)
    if '?' in raw or not words or len(words)>12 or re.search(r'\d',normalize(raw)) or any(w not in APPROVAL for w in words):
        return False
    said_yes=any(w in YES for w in words) or any(' '.join(words[i:i+n]) in YES for n in (2,3) for i in range(len(words)))
    said_confirm=any(contains(t,c) for c in CONFIRM)
    return said_yes or said_confirm or bool(re.search(r'\border\b|ऑर्डर',t) and GO_AHEAD.search(t))


def defers(raw):
    """"Let me check with the owner", "ruko ek minute": no decision yet, and no product or number in it."""
    norm=normalize(re.sub(r'\b(?:ek|one)\s+min(?:ute)?\b|एक मिनट','',clean(raw)))  # "ek minute" is not a quantity
    return bool(DEFER.search(clean(raw))) and not re.search(r'\d',norm) and not set(re.findall('[a-z]+',norm))&TERMS


def agreement(t):
    """(is it a yes, does it only confirm). "yes, confirm" and "haan ji, pakka" combine a yes with a confirmation.

    "Confirm" approves the order so far; it is not a yes to an optional product."""
    t=re.sub(r'\s+',' ',t.replace(',',' ')).strip()
    if t in YES:
        return True,False
    if t in CONFIRM:
        return True,True
    words=t.split()
    for i in range(1,len(words)):
        left,right=' '.join(words[:i]),' '.join(words[i:])
        if left in YES and (right in CONFIRM or right in YES or right in ('please','ji')):
            return True,right in CONFIRM
    return False,False


def amount(value):
    return f'{value:,.2f}'.removesuffix('.00')


def note(s,who,message):
    s['transcript'].append({'speaker':who,'text':message,'time':now(),'language':s['language']})


class Desk:
    def __init__(self, path, catalog, model=None, planner=None, splitter=None):
        self.path = path
        self.cat = catalog
        # Optional: (catalog, context) -> action dict or None. Off in tests and without a key.
        self.model = model
        # Optional, behind a switch: (catalog, context) -> list of actions, asked before the rules.
        self.planner = planner
        # Optional, the default with a key: the same multi-action reading, asked only for compound turns
        # ("4 bachi hain, 6 aur bhej do, aur pichhli baar Gold ki jagah Active aaya tha").
        self.splitter = splitter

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
        started=time.monotonic()
        try:
            return self.attempt(cid,text,version,token,confidence,None,started=started)
        except Consult as ask:
            # Ask the model with no database lock held, then replay the turn with its reading.
            # Any failure replays the rules' own reply.
            if ask.first:
                actions=(self.planner or self.splitter)(self.cat,ask.context)
                return self.attempt(cid,text,version,token,confidence,'' if not actions else None,plan=actions,started=started)
            from .model import canonical
            action=self.model(self.cat,ask.context) if self.model else None
            phrase=canonical(self.cat,action) if action else None
            return self.attempt(cid,text,version,token,confidence,phrase or '',started=started,proposal=action if phrase else None)

    def attempt(self,cid,text,version,token,confidence,phrase,plan=None,started=None,proposal=None):
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            s=self.state(db,cid)
            prior=db.execute('SELECT result FROM requests WHERE call_id=? AND token=?',(cid,token)).fetchone()
            if prior:
                return json.loads(prior[0])
            if s['version']!=version or s['outcome']:
                raise Problem('Call has changed. Refresh the call before replying.',409)
            note(s,'retailer',text.strip())
            if plan:
                last=db.execute('SELECT COALESCE(MAX(id),0) FROM tasks').fetchone()[0]
                s['via_model']='plan'
                reply=self.execute(db,s,plan,text.strip())
                s.pop('via_model',None)
                s.pop('gave_up',None)
                db.execute("UPDATE tasks SET note=?||' | understood as: '||note WHERE call_id=? AND id>?",(text.strip(),cid,last))
            elif phrase is None and self.planner and self.plannable(s,text,confidence):
                raise Consult(self.context(s,text.strip(),history=True),first=True)
            elif phrase is None and self.splitter and self.compound(s,text) and self.plannable(s,text,confidence):
                raise Consult(self.context(s,text.strip(),history=True),first=True)
            elif phrase:
                last=db.execute('SELECT COALESCE(MAX(id),0) FROM tasks').fetchone()[0]
                s['via_model']=phrase
                checked=proposal
                if proposal and proposal.get('action') in ('order','remove','question'):
                    # The fallback is held to the same rule as model-first: product and quantity must come
                    # from the retailer's words or the open question, never from the model alone.
                    from .model import canonical
                    checked=self.supported(s,copy.deepcopy(proposal),text.strip())
                    phrase=canonical(self.cat,checked) if checked and checked['action']!='clarify' else None
                if checked and checked.get('action')=='clarify':
                    reply=self.clarify(db,s,checked)
                elif phrase:
                    reply=self.respond(db,s,phrase,None,heard=text.strip())
                else:
                    s.pop('via_model',None)
                    reply=self.respond(db,s,text.strip(),confidence)  # unsupported: the rules' own reply
                s.pop('via_model',None)
                s.pop('gave_up',None)
                # Follow-up tasks keep the retailer's own words, with the model's reading after them.
                db.execute("UPDATE tasks SET note=?||' | understood as: '||note WHERE call_id=? AND id>?",(text.strip(),cid,last))
            else:
                before=copy.deepcopy(s) if self.model else None
                reply=self.respond(db,s,text.strip(),confidence)
                if s.pop('gave_up',False) and self.model and phrase is None and (confidence is None or confidence>=0.65):
                    raise Consult(self.context(before,text.strip()))
            note(s,'agent',reply)
            if started is not None:
                s['transcript'][-1]['took_ms']=round((time.monotonic()-started)*1000)
            s['version']+=1
            result=self.view(db,s)
            db.execute('UPDATE calls SET data=? WHERE id=?',(pack_json(s),cid))
            db.execute('INSERT INTO requests VALUES(?,?,?)',(cid,token,pack_json(result)))
            return result

    def close(self,db,s,kind,key,detail=None):
        s.update(phase='closed',outcome=kind,pending=[],offered=None,queued=None)
        if detail is not None:
            db.execute('INSERT INTO tasks(call_id,kind,note,created) VALUES(?,?,?,?)',(s['id'],kind,detail,now()))
        if kind=='opt_out':
            db.execute('INSERT OR IGNORE INTO suppressed VALUES(?)',(s['retailer'],))
        return say(s,key)

    def offer_callback(self,s):
        """An ordinary refusal gets one optional callback offer. Opt-outs never reach here."""
        s.update(phase='callback_offer',pending=[],offered=None,callback_offered=True,queued=None)
        return say(s,'offer_callback')

    def unsure(self,db,s):
        # Whatever was misheard may have been a correction: the last read-back can no longer be confirmed.
        s['confirmable']=False
        s['unclear']+=1
        if s['unclear']>=3:
            return self.close(db,s,'human','human',s['transcript'][-1]['text'])
        return say(s,'repeat')

    def review(self,s):
        if not s['cart']:
            s.update(phase='shopping',pending=[],offered=None)
            return say(s,'empty')
        s.update(phase='review',pending=[],offered=None,confirmable=True)
        lines=self.lines(s)
        # One line: its price is the total, said once. Several lines: each with its own price.
        items=speak_lines(s,[(f"{x['product']} {x['pack']}",x['quantity'],amount(x['line_value_inr'])) for x in lines],priced=len(lines)>1)
        return say(s,'summary',lines=items,total=amount(sum(x['line_value_inr'] for x in lines)))

    def validate(self,db,s,sku,qty):
        p=self.cat.products[sku]
        available=self.stock(db,s,sku)
        if available==0 or qty is not None and qty>available:
            msg=say(s,'out' if not available else 'stock',available=available,name=label(p))
            if not available:
                alt=next((k for k,v in self.cat.products.items() if k!=sku and v['Product_Name']==p['Product_Name'] and self.stock(db,s,k)>0),None)
                if alt:
                    msg+=' '+say(s,'alternative',name=label(self.cat.products[alt]))
                    s.update(phase='alternative',pending=[alt])
                else:
                    msg+=' '+say(s,'need')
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

    def after_edit(self,db,s,changed=True):
        """Say the basket was updated only if it was: a repeated quantity is read back, not announced."""
        s.update(pending=[],offered=None,unclear=0)
        added=say(s,'added')+' ' if changed else ''
        queued=s.pop('queued',None)
        if queued and s['phase']!='closed':
            # The rest of an earlier sentence ("2 carton Livon and 10 Set Wet"), held while one item was asked about.
            s['phase']='shopping'
            rest=self.respond(db,s,' and '.join(queued),None,nested=True)
            return rest if rest.startswith(say(s,'added')) else added+rest
        if not s['cross_seen']:
            offers=self.cat.offers(db,s['retailer'],s['cart'])
            if offers:
                o=offers[0]
                s.update(phase='cross',offered=o,cross_seen=True,pending=[o['sku']])
                return added+say(s,'trade' if o['trade_up'] else 'cross',qty=o['qty'],name=o['name'])
        return added+self.review(s)

    def quote(self,db,s,sku):
        p=self.cat.products[sku]
        return say(s,'price',name=label(p),price=p['Distributor_Billing_Price_INR'],mrp=p['MRP_INR'],available=self.stock(db,s,sku))

    def resume(self,s):
        """Return to whatever the retailer still owes an answer to."""
        phase,pending=s['phase'],s['pending']
        products=self.cat.products
        if phase in ('quantity','alternative') and pending:
            return say(s,'quantity',name=label(products[pending[0]]))
        if phase=='disambiguate' and pending:
            return say(s,'ambiguous',items=', '.join(label(products[k]) for k in pending))
        if phase=='suggestion' and s['offered']:
            return say(s,'history',**s['offered'])
        if phase=='cross' and s['offered']:
            o=s['offered']
            return say(s,'trade' if o['trade_up'] else 'cross',qty=o['qty'],name=o['name'])
        if phase=='repeat' and pending:
            return say(s,'same')
        if phase=='callback_offer':
            return say(s,'offer_callback')
        if s['cart']:
            return self.review(s)
        s.update(phase='shopping',pending=[],offered=None)
        return say(s,'need')

    def ask_count(self,s,sku):
        """How many packs: the first time a product the outlet has bought comes up, with its last purchase as
        context, as in the brief ("pichhli baar 500 ml ke 12 liye the... is baar kitna?"). No number is proposed."""
        h=self.cat.history[s['retailer']].get(sku)
        seen=s.setdefault('recalled',[])
        if h and sku not in seen:
            seen.append(sku)
            return say(s,'recall',name=label(self.cat.products[sku]),last=int(h['Last_Order_Quantity_Units']),
                       days=int(h['Days_Since_Last_Order']))
        return say(s,'quantity',name=label(self.cat.products[sku]))

    def recommend(self,db,s):
        """"Aap hi bata do": the outlet's most due product with a suggested count (history and stock)."""
        offers=[o for o in self.cat.offers(db,s['retailer']) if o['sku'] not in s['cart']]
        if not offers:
            return None
        o=offers[0]
        s.update(phase='suggestion',offered=o,pending=[o['sku']])
        return say(s,'history',**o)

    def history_offer(self,db,s,sku):
        """Offer the outlet's last quantity of one SKU, naming both, for "same as last time".

        Stock is checked before suggesting: never offer more than the distributor holds (R004 bought 12
        Saffola Active last time; 6 are available, so 6 are offered)."""
        h=self.cat.history[s['retailer']].get(sku)
        available=self.stock(db,s,sku)
        if not h or available==0:
            return None
        last=int(h['Last_Order_Quantity_Units'])
        return dict(sku=sku,name=label(self.cat.products[sku]),qty=min(last,available),last=last,days=int(h['Days_Since_Last_Order']),trade_up=False)

    def same_as_last(self,db,s,raw):
        """Read back what "the same as last time" would mean and ask, rather than add it."""
        ids,_,named=ground(normalize(raw),self.cat.products)
        if named and len(ids)==1:
            sku=ids[0]
        elif s['phase'] in ('suggestion','quantity','alternative','cross') and s['pending']:
            sku=s['pending'][0]
        else:
            sku=None
        offer=self.history_offer(db,s,sku) if sku else None
        if sku and not offer and self.cat.history[s['retailer']].get(sku):
            return self.validate(db,s,sku,1)  # bought before, out of stock now: say so and offer what is in stock
        if offer:
            s.update(phase='suggestion',offered=offer,pending=[sku])
            return say(s,'history',**offer)
        rows=self.cat.history[s['retailer']]
        if not rows:
            s.update(phase='shopping',offered=None,pending=[])
            return say(s,'need')
        days=min(int(h['Days_Since_Last_Order']) for h in rows.values())
        latest=sorted(k for k,h in rows.items() if int(h['Days_Since_Last_Order'])==days)
        if len(latest)==1:
            offer=self.history_offer(db,s,latest[0])
            if not offer:
                return self.validate(db,s,latest[0],1)
            s.update(phase='suggestion',offered=offer,pending=latest)
            return say(s,'history',**offer)
        s.update(phase='repeat',offered=None,pending=latest)
        return say(s,'previous',days=days,items=speak_lines(s,[(n,q,None) for n,q in self.last_order(s)[1]],priced=False))+' '+say(s,'same')

    def last_order(self,s):
        """The outlet's most recent order in purchase history: (days ago, [(product pack, qty), ...])."""
        rows=self.cat.history[s['retailer']]
        if not rows:
            return None
        days=min(int(h['Days_Since_Last_Order']) for h in rows.values())
        items=[(label(self.cat.products[k]),int(h['Last_Order_Quantity_Units']))
               for k,h in sorted(rows.items()) if int(h['Days_Since_Last_Order'])==days]
        return days,items

    def answer_questions(self,db,s,raw,confidence):
        """Split "send X and Y. What does Z cost?" into its order and its question."""
        sentences=[x for x in re.split(r'(?<=[.?!।])\s+',raw.strip()) if clean(x)]
        if len(sentences)<2:
            return None
        asks=[x for x in sentences if INDEX.predict(clean(x)) in QUESTIONS]
        rest=[x for x in sentences if x not in asks]
        if not asks or not rest:
            return None
        # The retailer said any yes before hearing these answers: it cannot place the order.
        s['confirmable']=False
        answers=[]
        for question in asks:
            ids,_,_=ground(normalize(question),self.cat.products)
            if len(ids)==1:
                answers.append(self.quote(db,s,ids[0]))
            elif ids:
                answers.append(say(s,'options',items=', '.join(label(self.cat.products[k]) for k in ids)))
        # Answer first, then let the order part end the turn with its own question.
        return ' '.join(answers+[self.respond(db,s,' '.join(rest),confidence,nested=True)])

    def swap(self,s,raw):
        """A count correction whose old number is exactly one basket line's count, said as "X ki jagah Y",
        "Y instead of X", "Y, not X" or "X nahi, Y": that line, rewritten as a plain order for Y packs."""
        if not s['verified'] or not s['cart']:
            return None
        t=re.sub(r'[,.!?।]',' ',clean(raw))
        m=(re.search(r'(?<!\S)(\d+)\s+(?:packs?\s+|पैक\s+)?(?:ki jagah|ke bajaye|ke bajay|ke badle|की जगह|के बजाय|के बदले|nahi|nahin|नहीं)\s+(\d+)(?!\S)',t)
           or re.search(r'(?<!\S)(?:not|instead of)\s+(\d+)\s+(?:packs?\s+)?(?:but\s+|make it\s+)?(\d+)(?!\S)',t))
        if m:
            old,new=int(m[1]),int(m[2])
        else:
            m=re.search(r'(?<!\S)(\d+)\s+(?:packs?\s+)?(?:not|instead of|rather than)\s+(\d+)(?!\S)',t)
            if not m:
                return None
            new,old=int(m[1]),int(m[2])
        hits=[k for k,q in s['cart'].items() if q==old]
        if len(hits)!=1 or old==new:
            return None
        p=self.cat.products[hits[0]]
        named=set(re.findall('[a-z]+',normalize(raw)))&TERMS
        if named-set(normalize(p['Product_Name']).split()):
            return None  # another product is named: leave it to the usual reading
        return f"{p['Product_Name']} {p['Pack_Size']} {new} pack"

    def past_offer(self,s,raw):
        """The rest of a turn that opens by declining the offered product and goes on to order another one."""
        clauses=[x for x in re.split(r'\s*[,.;!।]\s*',raw) if x.strip()]
        offered=set(normalize(s['offered']['name']).split())
        refusal=set(NO)|{'not','mat','dont',"don't",'nope'}
        filler={'actually','ji','wo','woh','ye','yeh','that','this','one','thanks','thank','you','chahiye','bhai','want','i'}
        declined,rest=False,[]
        for n,x in enumerate(clauses):
            words=set(normalize(x).split())
            if any(contains(clean(x),a) for a in LANG_NAMES):
                continue  # "let me speak in English": the language is already handled
            if words & refusal and not words-refusal-offered-filler:
                declined=True
                continue
            rest=[y for y in clauses[n:] if not any(contains(clean(y),a) for a in LANG_NAMES)]
            break
        rest=' '.join(rest) if declined else ''
        norm=normalize(rest)
        if rest and re.search(r'\d',norm) and set(re.findall('[a-z]+',norm))&TERMS:
            return rest
        return None

    def shelf(self,db,s,raw,confidence):
        """Record a shelf count without touching the basket; then ask what to send.

        "I only have 4 packs of Parachute 500 ml left" is stock on the shelf, not an order for 4. Any order
        said in the same breath ("4 bache hain, 10 bhej do") is handled after the shelf count."""
        segments=[x for x in re.split(r'\s*[,;.।]\s*|\s+(?:but|lekin|par|and|aur|लेकिन|और|पर)\s+',raw) if x.strip()]
        parts=[]
        for x in segments:
            m=SHELF_END.search(clean(x))
            tail=clean(x)[m.end():] if m else ''
            parts+= [clean(x)[:m.end()],tail] if m and re.search(r'\d',normalize(tail)) else [x]
        counted=[x for x in parts if SHELF.search(clean(x)) and re.search(r'\d',PACK.sub(' ',normalize(x)))]
        if not counted:
            return None
        rest=' '.join(x for x in parts if x not in counted).strip()
        prior=s['pending'] or list(s['cart']) or ([s['offered']['sku']] if s['offered'] else [])
        notes,sku=[],None
        for x in counted:
            norm=normalize(x)
            qty=int(re.findall(r'\d+',PACK.sub(' ',norm))[0])
            ids,_,named=ground(norm,self.cat.products,prior)
            if not named and len(prior)==1:
                ids=prior
            if len(ids)==1:
                sku=ids[0]
                s.setdefault('shelf_stock',{})[sku]=qty
                notes.append(say(s,'shelf',qty=qty,name=label(self.cat.products[sku])))
        s['confirmable']=False  # the read-back, if any, is no longer the latest thing said
        if sku:
            s.update(phase='quantity',pending=[sku],offered=None)
        if rest and (re.search(r'\d',normalize(rest)) or set(re.findall('[a-z]+',normalize(rest)))&TERMS):
            return ' '.join(notes+[self.respond(db,s,rest,confidence,nested=True)])
        if sku:
            return ' '.join(notes+[say(s,'quantity',name=label(self.cat.products[sku]))])
        return ' '.join(notes+[self.resume(s)]) if notes else self.resume(s)

    def size_answer(self,part,options):
        """Answering "which pack?" with a size alone: "50" or "50 litre" picks the one option sized 50."""
        if set(re.findall('[a-z]+',part))&TERMS:
            return part  # a product is named: grounding reads its size; a count here is not a size
        sizes={k:Decimal(self.cat.products[k]['Pack_Size'].split()[0]) for k in options}
        family=lambda unit:'mass' if unit in ('g','kg') else 'volume'
        for n in re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])',part):
            unit=re.search(rf'(?<![\d.]){re.escape(n)}\s*(ml|litre|kg|g)\b',part)
            # "500 ग्राम" never picks a 500 ml bottle: a unit that was said must be the pack's kind of unit.
            match=[k for k,v in sizes.items() if v==Decimal(n)
                   and (not unit or family(unit[1])==family(self.cat.products[k]['Pack_Size'].split()[1]))]
            if len(match)==1:
                pack=normalize(self.cat.products[match[0]]['Pack_Size'])
                return re.sub(rf'(?<![\d.]){re.escape(n)}(?:\s*(?:ml|litre|kg|g)\b)?',pack,part,count=1)
        return part

    def one_option(self,part,options):
        """The offered option the words fit and no other does: its pack size, or a word only it has."""
        words=set(re.findall('[a-z]+',part))
        terms={k:set(normalize(self.cat.products[k]['Product_Name']).split())&TERMS for k in options}
        shared=set.intersection(*terms.values()) if terms else set()
        pack=PACK.search(part)
        fits=[k for k in options if (terms[k]-shared)&words
              or pack and normalize(self.cat.products[k]['Pack_Size']).replace(' ','')==pack[1]+pack[2]]
        if len(fits)>1 and pack:
            fits=[k for k in fits if (terms[k]-shared)&words] or fits
            sized=[k for k in fits if normalize(self.cat.products[k]['Pack_Size']).replace(' ','')==pack[1]+pack[2]]
            if len(sized)==1:
                return sized[0]  # "Saffola Oats 500 g": the name narrows to the oats, the size picks one
        return fits[0] if len(fits)==1 else None

    def compound(self,s,text):
        """A turn carrying two or more different things: a shelf count, an order, a complaint, a question."""
        if not s['verified'] or s['phase'] in ('identity','closed'):
            return False
        kinds=set()
        for clause in re.split(r'\s*[,;.!?।]\s*|\s+(?:but|lekin|par|magar|aur|and|लेकिन|और|पर|मगर)\s+',clean(text)):
            if not clause.strip():
                continue
            norm=normalize(clause)
            if complaint_like(clause) or INDEX.predict(clause)=='complaint':
                kinds.add('complaint')
            elif SHELF.search(clause) and re.search(r'\d',norm):
                kinds.add('shelf')
            elif QUESTION_FORM.search(clause) or INDEX.predict(clause) in QUESTIONS:
                kinds.add('question')
            elif re.search(r'\d',norm):
                kinds.add('order')
        return len(kinds)>=2

    def plannable(self,s,text,confidence):
        """Model-first asks the model, except where the application must decide alone."""
        t=clean(text)
        if confidence is not None and confidence<0.65:
            return False  # unclear audio is asked again, never interpreted
        if t in YES or t in NO or t in CONFIRM or agreement(t)[0] or s['phase']=='review' and (confirms_read_back(text) or self.echoes_cart(s,text) or defers(text)):
            return False  # explicit yes, no, confirmation and a deferred decision stay with the rules
        if re.fullmatch(r'\d+',normalize(text)) or INDEX.predict(t)=='stop':
            return False  # a bare number; an opt-out
        if not s['verified']:
            return False  # who is on the line is the rules' call; the model reads only what they cannot (the fallback)
        return True

    def echoes_cart(self,s,raw):
        """"Haan, yahi order hai. 13 pack Parachute Jasmine 200 ml. Confirm kar dijiye": a go-ahead that repeats the
        read-back. Binds only if every count, size and product said is the basket's own and nothing else is asked for."""
        if not s['cart'] or '?' in raw or HOLD_BACK.search(clean(raw)):
            return False
        norm=normalize(clean(raw))
        if not re.search(r'\d',norm):
            return False  # without the restated order, confirms_read_back decides
        names=set()
        for sku,qty in s['cart'].items():
            p=self.cat.products[sku]
            names|=set(normalize(p['Product_Name']).split())|set(normalize(p['Pack_Size']).split())
            norm=re.sub(rf'(?<![\w.]){volume(p):g}\s*(?:ml|g)\b|(?<![\w.]){p["Pack_Size"].split()[0]}\s*{p["Pack_Size"].split()[1]}\b',' ',norm)
            norm=re.sub(rf'(?<![\w.]){qty}(?![\w.])',' ',norm)
        left=[w for w in words_of(norm) if w not in names]
        if re.search(r'\d',' '.join(left)) or set(left)&TERMS:
            return False  # another number or product: a change, not a confirmation
        text=' '.join(left)
        return any(w in YES for w in left) or any(contains(text,c) for c in CONFIRM+YES)

    def supported(self,s,action,heard):
        """Keep SKU and quantity under application control: the retailer's words must support them."""
        # A product named in a complaint ("Gold ki jagah Active aaya tha") is about a past delivery, not this order.
        clauses=re.split(r'\s*[,;.!?।]\s*|\s+(?:but|lekin|magar|लेकिन|मगर)\s+',clean(heard))
        norm=normalize(' , '.join(x for x in clauses if x.strip() and not complaint_like(x)) or heard)
        numbers={int(n) for n in re.findall(r'\d+',norm)}
        # A number said as a size ("1 litre") is not a quantity: "saffola gold 1 litre 5" is 5 packs of 1 litre.
        counts={int(n) for n in re.findall(r'\d+',PACK.sub(' ',norm))}
        size_of=lambda text:{Decimal(m[1])*(1000 if m[2] in ('litre','kg') else 1) for m in PACK.finditer(text)}
        sizes=list(size_of(norm))
        parts=[x for x in re.split(r'\s+(?:and|aur|और)\s+|\s*[;,]\s*',norm) if x.strip()]
        rows=self.cat.history[s['retailer']]
        terms=lambda k:set(normalize(self.cat.products[k]['Product_Name']).split())&TERMS
        # Each product the retailer named, part by part ("2 Livon 50 ml aur 3 peanut butter").
        named=[n for n in (set(re.findall('[a-z]+',part))&TERMS for part in re.split(r'\s+(?:and|aur|और)\s+|\s*[;,]\s*',norm)) if n]
        for item in action['items']:
            sku=item['sku']
            p=self.cat.products[sku]
            own=[x for x in parts if terms(sku)&set(re.findall('[a-z]+',x))]
            said=set().union(*(size_of(x) for x in own))
            own_counts={int(n) for x in own for n in re.findall(r'\d+',PACK.sub(' ',x))}
            pack=Decimal(str(volume(p)))
            if said and pack not in said and not (item.get('qty') and item['qty']*pack in said):
                return None  # the retailer said this product's size, and it is another pack: the words win
            if named and not any(terms(sku)&n and len(terms(sku)&n)==max(len(terms(k)&n) for k in self.cat.products) for n in named):
                # The words name another product ("Livon 50 ml" proposed as peanut butter): the words win.
                # Dropping the action hands the turn back to the rules.
                return None
            family=[k for k,v in self.cat.products.items() if v['Product_Name']==p['Product_Name']]
            ids,_,_=ground(norm,self.cat.products)
            known=set(s['pending'])|set(s['cart'])|({s['offered']['sku']} if s['offered'] else set())
            bought=[k for k in family if k in rows]
            size_word=(SMALL.search(norm) and sku==min(family,key=lambda k:volume(self.cat.products[k]))) or \
                      (LARGE.search(norm) and sku==max(family,key=lambda k:volume(self.cat.products[k])))
            mentioned=bool(terms(sku)&set(re.findall('[a-z]+',norm)))
            # A product word the rules do not know ("nariyal tel wala 500 ka 10"): the model may translate it
            # only when the retailer also said this pack's size and the quantity.
            evidenced=item.get('qty') in counts and int(Decimal(p['Pack_Size'].split()[0])) in numbers
            sibling=any(k in known for k in family)  # "the smaller one" while another pack of it is open
            # No product in the words ("chhe aur bhej do"): only the product the agent just asked about, or with no
            # open question the basket's only line. Another basket line or the model's own pick is a guess.
            asking=s['pending'][:1] or ([s['offered']['sku']] if s['offered'] else [])
            words_name=bool(set(re.findall('[a-z]+',norm))&TERMS)
            in_context=sku in known and (words_name or sku in asking or not asking and list(s['cart'])==[sku])
            if not (ids==[sku] or in_context or evidenced or size_word and (mentioned or sibling)
                    or mentioned and (len(family)==1 or bought==[sku])):
                if not mentioned and not ids and not (sibling and (size_word or words_name)):
                    return None  # nothing in the words points at this product: the model alone chose it
                if action['action']=='remove':
                    return None
                return {'action':'clarify','kind':'pack','items':[{'sku':k} for k in family]}
            qty=item.get('qty')
            # A total volume is the quantity ("10 litre" of the 1-litre pack) only when no count was said for it.
            if qty is not None and qty not in counts and (own_counts or not any(qty*pack==v for v in sizes)):
                item['qty']=None  # a number the retailer did not say: ask for it
        return action

    def clarify(self,db,s,action):
        skus=[i['sku'] for i in action['items']]
        if action.get('kind')=='product' and action.get('qty'):
            # "6 aur bhej do" with no product named and none being discussed: keep the 6, ask what for.
            s.update(phase='shopping',pending=[],offered=None,carry_qty=action['qty'])
            return say(s,'which',qty=action['qty'])
        if action.get('kind')=='quantity' and skus:
            s.update(phase='quantity',pending=skus[:1],offered=None)
            return say(s,'quantity',name=label(self.cat.products[skus[0]]))
        if len(skus)>1:
            s.update(phase='disambiguate',pending=skus,offered=None)
            return say(s,'ambiguous',items=', '.join(label(self.cat.products[k]) for k in skus))
        return self.unsure(db,s)

    def execute(self,db,s,plan,heard):
        """Run the model's actions through the rules, one by one; only the last reply keeps its question."""
        from .model import canonical
        rank=['yes','no','language','who','complaint','discount','observation','order','remove','question']
        replies=[]
        first=True
        ordered=sorted(plan,key=lambda a:rank.index(a['action']) if a['action'] in rank else len(rank))
        owed=None
        for n,action in enumerate(ordered):
            if action['action']=='observation':
                for item in action['items']:
                    # A shelf count needs the same evidence as an order: never the model's guess of the product.
                    checked=self.supported(s,{'action':'order','items':[dict(item)]},heard)
                    if not checked or checked['action']!='order':
                        continue
                    if item['qty'] is not None and item['qty'] in {int(n) for n in re.findall(r'\d+',normalize(heard))}:
                        s.setdefault('shelf_stock',{})[item['sku']]=item['qty']
                        replies.append(say(s,'shelf',qty=item['qty'],name=label(self.cat.products[item['sku']])))
                continue
            if action['action'] in ('order','remove','question'):
                said=[i['qty'] for i in action['items'] if i.get('qty') in {int(n) for n in re.findall(r'\d+',normalize(heard))}]
                action=self.supported(s,action,heard)
                if action is None and said and len(said)==1:
                    action={'action':'clarify','kind':'product','qty':said[0],'items':[]}
                if action is None:
                    continue
            if action['action']=='clarify':
                replies.append(self.clarify(db,s,action))
                break
            phrase=canonical(self.cat,action)
            if not phrase:
                continue
            before=dict(s['cart'])
            s['more_to_come']=n<len(ordered)-1  # a complaint need not return to the old question: the next action leads
            replies.append(self.respond(db,s,phrase,None,nested=not first,heard=heard))
            s.pop('more_to_come',None)
            if s.pop('owes_question',False):
                owed=len(replies)-1
            first=False
            if s['outcome'] or action['action']=='order' and s['cart']==before:
                break  # the call ended, or the order needs an answer first (stock, quantity, pack)
        if not replies:
            return self.respond(db,s,heard,None)
        if owed==len(replies)-1 and not s['outcome']:
            replies[-1]+=' '+self.resume(s)  # everything after the complaint was set aside: ask the open question again
        statements=[' '.join(x for x in re.split(r'(?<=[.?!।])\s+',r) if not x.rstrip().endswith('?')) for r in replies[:-1]]
        return ' '.join([x for x in statements if x]+[replies[-1]])

    def context(self,s,text,history=False):
        """What the model sees: the last few lines, the basket and what the agent is waiting for."""
        lines=[f"{'Agent' if x['speaker']=='agent' else 'Retailer'}: {x['text']}" for x in s['transcript'][-5:-1]]
        lines.append(f'Retailer (this turn): {text}')
        basket=', '.join(f'{k} {label(self.cat.products[k])} x {q}' for k,q in s['cart'].items()) or 'empty'
        waiting={'identity':'whether this is the shop and they can talk','suggestion':'yes/no to the suggested product',
                 'cross':'yes/no to the suggested extra product','quantity':'how many packs','disambiguate':'which pack size',
                 'review':'confirmation of the order read back','callback_offer':'yes/no or a time for a callback',
                 'alternative':'yes/no to the in-stock alternative','repeat':'yes/no to repeating the last order'}.get(s['phase'],'what they need')
        pending=', '.join(f'{k} {label(self.cat.products[k])}' for k in s['pending'])
        extra=[]
        if history:
            rows=self.cat.history[s['retailer']]
            extra=['Outlet usually buys: '+(', '.join(f"{k} {label(self.cat.products[k])} (last {h['Last_Order_Quantity_Units']} packs)"
                                                   for k,h in sorted(rows.items())) or 'no history')]
        return '\n'.join(lines+[f'Basket: {basket}',f'Agent is waiting for: {waiting}'+(f' (about {pending})' if pending else '')]+extra)

    def respond(self,db,s,raw,confidence,nested=False,heard=None):
        t=clean(raw)
        # Treat uncertain speech as untrusted, even if its transcript sounds affirmative.
        if confidence is not None and confidence<0.65:
            return self.unsure(db,s)
        if not nested:
            spoken=heard or raw
            lang=language_in(t) or (language_in(clean(heard)) if heard else None)
            if lang:
                s['language']=lang
                s['english_turns']=0
            elif english_turn(spoken):
                # Two English sentences in a row is a preference; one is ordinary code-mixing.
                s['english_turns']=s.get('english_turns',0)+1
                if s['english_turns']>=2:
                    s['language']='English'
            else:
                s['english_turns']=0
            if self.blocked(db,s['retailer']):
                return self.close(db,s,'opt_out','stop')
        intent=INDEX.predict(t)
        if s['phase']=='identity' and intent=='decline' and GO_ON.search(t) and not NO_CALL.search(t):
            intent=None  # "haan, bolo, kya chahiye? time kam hai": go ahead, quickly; not a refusal
        if s['phase']=='callback_offer' and TALK_NOW.search(t) and not NO_CALL.search(t):
            # "Nahi, abhi baat kar lo": no to the callback, yes to talking now.
            if not s['verified']:
                s['phase']='identity'
                return say(s,'verify',shop=self.cat.retailers[s['retailer']]['Retailer_Name'])
            s['phase']='shopping'
            return self.resume(s)
        if intent=='summary' and s['verified'] and not nested:
            rest=ALL_DONE.sub(' ',t).strip(' ,.')
            norm=normalize(rest)
            if re.search(r'\d',norm) and set(re.findall('[a-z]+',norm))&TERMS:
                # "Parachute 500 ml 6 packs, bas itna hi": the order, then the read-back; no cross-sell.
                s['cross_seen']=True
                reply=self.respond(db,s,rest,confidence,nested=True)
                if s['cart'] and s['phase'] in ('shopping','cross','suggestion'):
                    s.update(phase='shopping',offered=None,pending=[])
                    return self.review(s)
                return reply
        if rejected_number(normalize(raw)):
            intent=None  # "7 nahi chahiye" turns down a number, not the order: handled below
        if s['phase']=='review' and s['cart'] and intent not in ('complaint','cancel','stop','wrong','human') and defers(raw):
            # "I'll confirm once the owner approves": nothing is placed. The draft stays open; a later yes
            # gets a fresh read-back first, and a time books a callback that carries the draft.
            if WHEN.search(t) or asks_callback(t):
                draft=', '.join(f"{x['product']} {x['pack']} × {x['quantity']}" for x in self.lines(s))
                return self.close(db,s,'callback','callback',raw+' | Confirmation deferred; draft not placed: '+draft)
            s.update(confirmable=False,pending=[],offered=None)
            return say(s,'held')
        if s['verified'] and s['phase'] not in ('identity','closed'):
            shelf=self.shelf(db,s,raw,confidence)
            if shelf is not None:
                return shelf
        if s['verified'] and s['phase'] in ('suggestion','cross') and s['cart'] and THATS_ALL.fullmatch(re.sub(r'[,.!?।]',' ',t).strip()):
            # "Nahi bas", "bas itna hi" to an offer: no to the offer, and the order is complete.
            s.update(offered=None,pending=[])
            return self.review(s)
        if s['verified'] and s['phase']=='shopping' and not s['pending'] and ASK_ME.search(t):
            tip=self.recommend(db,s)
            if tip:
                return tip
        if s['verified'] and s['phase'] in ('suggestion','cross') and s['offered']:
            norm=normalize(t)
            counts=re.findall(r'\d+',PACK.sub(' ',norm))
            others=set(re.findall('[a-z]+',norm))&TERMS-set(normalize(s['offered']['name']).split())
            if len(counts)==1 and not others and not PACK.search(norm) and not BOX.search(norm) and not HOLD_BACK.search(t) \
                    and not QUESTION_FORM.search(raw) and not re.search(r"\b(?:make it|make that|change|actually|badal\w*|update)\b|बदल",t):
                # "I would like 5 packs" to "3 packs of Saffola Active?": the offered product, the retailer's number.
                o=s['offered']
                s.update(phase='shopping',offered=None,pending=[])
                return self.respond(db,s,f"{o['name']} {counts[0]} pack",confidence,nested=True)
        if s['phase']=='disambiguate' and s['pending']:
            names={self.cat.products[k]['Product_Name'] for k in s['pending']}
            norm=normalize(t)
            sizes=list(PACK.finditer(norm))
            if len(names)==1 and len(sizes)>=2 and not set(re.findall('[a-z]+',norm))&TERMS:
                # "1 litre ke 3 aur 5 litre ke 2" to "which pack?": each size is a line of that product.
                name=names.pop()
                s.update(phase='shopping',pending=[],offered=None)
                return self.respond(db,s,PACK.sub(lambda m:f'{name} {m[0]}',norm),confidence,nested=True)
        swap=self.swap(s,raw)
        if swap:
            # "15 ki jagah 20 kar do" while another product is on offer: the 15 is a basket line, not the offer.
            s.update(phase='shopping',offered=None,pending=[])
            return self.respond(db,s,swap,confidence,nested=True)
        if s['verified'] and s['phase'] in ('suggestion','cross') and s['offered']:
            rest=self.past_offer(s,raw)
            if rest:
                # "Nahi, Saffola nahi. Aloe vera ke 5 daal do": the offer is declined and the new item is the order.
                s.update(phase='shopping',offered=None,pending=[])
                return self.respond(db,s,rest,confidence,nested=True)
        if s['phase']=='review' and s['cart'] and QUESTION_FORM.search(raw) and (agreement(t)[0] or any(contains(t,c) for c in CONFIRM)) \
                and not re.search(r'\d',normalize(raw)) and not set(re.findall('[a-z]+',normalize(raw)))&TERMS:
            # "Can you confirm?" asks; it does not approve. Ask the one question that settles it.
            return say(s,'place_now') if s.get('confirmable',True) and not s.get('via_model') else self.review(s)
        if s['phase']=='review' and not s.get('via_model') and not agreement(t)[0] and (confirms_read_back(raw) or self.echoes_cart(s,raw)):
            # "Haan sahi hai, laga do order" right after the read-back: explicit, so it binds like "yes".
            return self.commit(db,s) if s.get('confirmable',True) else self.review(s)
        if s['verified'] and s['cart'] and s['phase'] in ('review','shopping') and not s.get('via_model') and not agreement(t)[0] \
                and intent not in ('complaint','cancel','stop','wrong','human','callback','discount','summary') and leans_yes(raw):
            # "Haan kar do, jaldi bhejna": the retailer is approving in their own words. Never deaf to it:
            # one short yes/no question if the read-back stands, otherwise the read-back itself.
            s['unclear']=0
            if s['phase']=='review' and s.get('confirmable',True):
                return say(s,'place_now')
            return self.review(s)
        if intent in ('decline','cancel') and t in NO and s['phase'] in ('suggestion','cross','alternative','repeat'):
            intent=None  # "नहीं चाहिए" to one suggested product declines that product, not the call
        if intent=='complaint' and s['verified']:
            # Log it for a person, then carry on with the order the retailer was placing.
            last=self.last_order(s)
            detail=raw+(' | Last order on record: '+', '.join(f'{n} × {q}' for n,q in last[1])+f' ({last[0]} days ago)' if last else '')
            db.execute('INSERT INTO tasks(call_id,kind,note,created) VALUES(?,?,?,?)',(s['id'],'complaint',detail,now()))
            reply=say(s,'complaint')
            if last:
                reply+=' '+say(s,'previous',days=last[0],items=speak_lines(s,[(n,q,None) for n,q in last[1]],priced=False))
            if s.get('more_to_come'):
                s['owes_question']=True  # execute() asks it if nothing after this produces a reply
                return reply
            return reply+' '+self.resume(s)
        if intent=='decline' and s['cart']:
            # "Nothing more" with a draft basket means finish, not abandon.
            s.update(offered=None,pending=[])
            return self.review(s)
        if intent=='cancel':
            # "Cancel the entire order" empties the draft, unlike "nothing more", which finishes it.
            had=bool(s['cart'])
            s['cart'].clear()
            s.update(pending=[],offered=None,confirmable=False)
            reply=say(s,'cancelled')+' ' if had else ''
            if asks_callback(t):
                # "Cancel the order and call me tomorrow": the follow-up carries no cancelled draft.
                note=raw+(' | Draft cancelled during the call; nothing to deliver.' if had else '')
                return reply+self.close(db,s,'callback','callback',note)
            if not s.get('callback_offered'):
                return reply+self.offer_callback(s)
            return reply+self.close(db,s,'declined','bye')
        if intent=='keep':
            # "Don't cancel the order": nothing changes; read the draft back so the retailer can confirm it.
            return self.review(s) if s['cart'] else self.resume(s)
        if intent=='nocallback':
            # "Please do not book a callback yet": no task. Mid-order, carry on with the order.
            s['callback_offered']=True
            if s['phase']=='callback_offer' or not s['verified'] or not s['cart'] and s['phase']=='shopping':
                return self.close(db,s,'declined','bye')
            return self.resume(s)
        if intent=='decline' and not s.get('callback_offered'):
            return self.offer_callback(s)
        if intent=='browse' and s['verified']:
            # "Aur kya-kya hai?": name what this outlet usually buys that is in stock, then ask.
            skip=set(s['cart'])|({s['offered']['sku']} if s['offered'] else set())
            names=[o['name'] for o in self.cat.offers(db,s['retailer']) if o['sku'] not in skip][:4]
            s.update(phase='shopping',pending=[],offered=None)
            return (say(s,'options',items=', '.join(names))+' ' if names else '')+say(s,'need')
        if intent in ('stop','wrong','callback','complaint','human','insight','decline','end'):
            kind,key={'stop':('opt_out','stop'),'wrong':('wrong_contact','wrong'),'decline':('declined','bye'),'end':('declined','bye')}.get(intent,(intent,intent))
            detail=raw
            if intent in ('callback','human') and s['cart']:
                # Whoever follows up should see the order the retailer had started.
                detail+=' | Draft: '+', '.join(f"{x['product']} {x['pack']} × {x['quantity']}" for x in self.lines(s))
            return self.close(db,s,kind,key,detail if intent in ('callback','complaint','human','insight') else None)
        if intent=='repeat':
            return self.unsure(db,s)
        if intent=='whoami':
            # "Aap kaun?" deserves an answer, then the question the retailer still owes.
            if s['phase']=='identity':
                return say(s,'intro')+' '+say(s,'verify',shop=self.cat.retailers[s['retailer']]['Retailer_Name'])
            return say(s,'intro')+' '+self.resume(s)
        yes,confirm_only=agreement(t)
        no=t in NO
        explicit_lang=any(contains(t,a) for a in LANG_NAMES)
        if s['phase']=='callback_offer':
            words=t.replace(',',' ').split()
            refused=no or any(w in NO for w in words)
            # "Haan theek hai" accepts; "achha ruko, parachute 500 ml 4 pack" is an order, not a yes.
            opens_yes=bool(words) and (words[0] in YES or ' '.join(words[:2]) in YES)
            ordering=re.search(r'\d',normalize(raw)) or set(re.findall('[a-z]+',normalize(raw)))&TERMS
            refused=refused or bool(NO_CALL.search(t))
            if (yes or (opens_yes and not ordering) or (WHEN.search(t) and not refused)) and not refused:
                when='' if WHEN.search(t) else '; no time given'
                return self.close(db,s,'callback','callback',raw+f' | Accepted the offered callback{when}.')
            if refused:
                return self.close(db,s,'declined','bye')
            # Anything else ("ruko, ek parachute bhej do") carries on as an ordinary turn.
            s['phase']='shopping' if s['verified'] else 'identity'
        if s['phase']=='identity':
            words=t.replace(',',' ').split()
            refused=any(w in NO for w in words)
            if refused and words and (words[0] in YES or ' '.join(words[:2]) in YES) and GO_ON.search(t) and not NO_CALL.search(t):
                refused=False  # "haan, bolo, kya chahiye? time nahi hai zyada": yes, go ahead, quickly
            # "haan bataiye, parachute ka stock kam hai": an affirmative opening counts as consent.
            affirm=t in YES or bool(re.fullmatch(r"yes[, ]+(?:i am|this is|i'm|speaking|i have time|now is fine|go ahead|that.s right).*",t)) \
                or (bool(words) and (words[0] in YES or ' '.join(words[:2]) in YES) and not refused)
            shop=self.cat.retailers[s['retailer']]['Retailer_Name']
            if denies_shop(t,shop):
                # Never disclose the outlet's purchases to someone who says this is not the outlet.
                return self.close(db,s,'wrong_contact','wrong',raw)
            # Who is listening is unclear ("yes, I work next door"), or only the model heard a yes: nothing about
            # the outlet is said until the retailer's own plain yes to one direct question.
            doubtful=bool(UNSURE_WHO.search(t)) or bool(affirm and s.get('via_model'))
            if s.get('asked_who'):
                if no or (refused and not affirm):
                    return self.close(db,s,'wrong_contact','wrong',raw)
                if doubtful or not affirm:
                    # Still unclear after the direct question: end without disclosure, with one callback offer.
                    return self.offer_callback(s) if not s.get('callback_offered') else self.close(db,s,'declined','bye')
            elif doubtful:
                s['asked_who']=True
                return say(s,'who_check',shop=shop)
            if no or (refused and not affirm):
                return self.offer_callback(s) if not s.get('callback_offered') else self.close(db,s,'declined','bye')
            if not affirm:
                s['gave_up']=True  # the rules could not place this turn: the model may be consulted
                return say(s,'verify',shop=self.cat.retailers[s['retailer']]['Retailer_Name'])
            s.update(verified=True,phase='shopping',unclear=0)
            if re.search(r'\d',normalize(raw)) and set(re.findall('[a-z]+',normalize(raw)))&TERMS:
                # "Ji hai, Parachute 1 litre ke 10 packet kar do": verified, and the order comes first.
                return self.respond(db,s,raw,confidence,nested=True)
            offers=self.cat.offers(db,s['retailer'])
            mentioned=set(re.findall('[a-z]+',normalize(raw)))&TERMS
            # Lead with the brand the retailer just said is running low; otherwise ask what they need.
            offers=[o for o in offers if mentioned & set(normalize(o['name']).split())] if mentioned else []
            if offers:
                s.update(phase='quantity',offered=None,pending=[offers[0]['sku']])
                return self.ask_count(s,offers[0]['sku'])
            return say(s,'need')
        if not nested:
            combined=self.answer_questions(db,s,raw,confidence)
            if combined:
                return combined
        if intent=='discount':
            # Quote list prices only; a representative decides terms. Keep whatever was being asked.
            db.execute('INSERT INTO tasks(call_id,kind,note,created) VALUES(?,?,?,?)',(s['id'],'discount',raw,now()))
            return say(s,'discount')+' '+self.resume(s)
        if intent=='summary' or intent is None and s['cart'] and ORDER_QUERY.search(t):
            return self.review(s)
        if explicit_lang and re.search(r'\d',normalize(raw)) and not nested:
            # "Okay, I'll continue in English. Give me 5 of those": the language is set; the order is the rest.
            rest=' '.join(x for x in re.split(r'(?<=[.?!।])\s+|\s*,\s*',raw) if x.strip() and not any(contains(clean(x),a) for a in LANG_NAMES))
            if rest and rest!=raw:
                return self.respond(db,s,rest,confidence,nested=True)
        if explicit_lang and not any(contains(t,b) for b in ('parachute','saffola','order','livon','nihar','पैराशूट','सफोला')) \
                and not re.search(r'\d',normalize(raw)):
            # Switching language must not drop the question the retailer was answering.
            return say(s,'switched')+' '+self.resume(s)
        if SAME.search(t) and not re.search(r'\d',normalize(raw)):
            return self.same_as_last(db,s,raw)
        rejected=rejected_number(normalize(raw))
        if rejected and s['verified']:
            # "Not 7 packs", "7 nahi chahiye" reject a number without giving one: change nothing and ask.
            number=int(rejected.group(1) or rejected.group(2))
            matching=[k for k,q in s['cart'].items() if q==number]
            ids,_,named=ground(normalize(raw),self.cat.products,list(s['cart']))
            named_line=[k for k in ids if k in s['cart']] if named else []
            line=(named_line if len(named_line)==1 else []) or s['pending'][:1] or (matching if len(matching)==1 else []) \
                or (list(s['cart']) if len(s['cart'])==1 else [])
            s['confirmable']=False
            if line:
                s.update(phase='quantity',pending=line,offered=None)
                return say(s,'quantity',name=label(self.cat.products[line[0]]))
            s.update(phase='shopping',pending=[],offered=None)
            return say(s,'clarify')
        phase=s['phase']
        carried=s.pop('asking',None) if phase=='disambiguate' else None
        s.pop('asking',None)
        carried_qty=s.pop('carry_qty',None) if phase in ('disambiguate','shopping') else None
        s.pop('carry_qty',None)
        if yes:
            s['unclear']=0
            if phase=='review':
                # A yes binds only to a read-back nothing has cast doubt on since.
                # The model's reading of a yes never places an order: it earns a fresh read-back.
                if s.get('via_model') and s.get('confirmable',True):
                    s['held_confirmations']=s.get('held_confirmations',0)+1
                return self.commit(db,s) if s.get('confirmable',True) and not s.get('via_model') else self.review(s)
            if phase in ('suggestion','cross') and s['offered'] and confirm_only:
                s.update(offered=None,pending=[])
                return self.review(s)
            if phase in ('suggestion','cross') and s['offered']:
                o=s['offered']
                err=self.validate(db,s,o['sku'],o['qty'])
                if err:
                    return err
                before=dict(s['cart'])
                if o.get('trade_up'):
                    s['cart'].pop('P002',None)
                s['cart'][o['sku']]=o['qty']
                return self.after_edit(db,s,s['cart']!=before)
            if phase=='repeat' and s['pending'] and not confirm_only:
                rows=self.cat.history[s['retailer']]
                # Repeat within stock: each line capped at what the distributor holds; the read-back shows it.
                wanted={sku:min(int(rows[sku]['Last_Order_Quantity_Units']),self.stock(db,s,sku)) for sku in s['pending']}
                wanted={k:q for k,q in wanted.items() if q>0}
                if not wanted:
                    return self.validate(db,s,s['pending'][0],1)
                before=dict(s['cart'])
                s['cart'].update(wanted)
                return self.after_edit(db,s,s['cart']!=before)
            if phase=='quantity' and s['pending']:
                return self.resume(s)  # "Haan" is not a number: ask the open quantity again.
            if phase=='alternative':
                s['phase']='quantity'
                sku=s['pending'][0]
                return self.quote(db,s,sku)+' '+say(s,'quantity',name=label(self.cat.products[sku]))
            return self.review(s) if s['cart'] else say(s,'need')
        if no:
            if phase=='cross':
                return self.review(s)
            if phase=='shopping' and not s['cart'] and not s.get('callback_offered'):
                # "What are you running low on?" - "Nothing": a refusal.
                return self.offer_callback(s)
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
            s['gave_up']=True  # the rules could not place this turn: the model may be consulted
            return say(s,'multi')
        staged={}
        converted=[]
        before_turn=dict(s['cart'])
        def hold(i,reply):
            # A question about one item must not lose the others said in the same breath: lines already
            # understood join the basket, and the rest wait until this question is answered (see after_edit).
            s['cart'].update(staged)
            if parts[i+1:]:
                s['queued']=parts[i+1:]
            return ' '.join(([say(s,'added')] if s['cart']!=before_turn else [])+converted+[reply])
        for i,part in enumerate(parts):
            if phase=='disambiguate' and prior:
                part=self.size_answer(part,prior)  # "50", "50 litre", "50 ke 10" to "which pack: 100 ml or 50 ml?"
            ids,remainder,named=ground(part,self.cat.products,prior)
            if phase=='disambiguate' and prior and not any(k in prior for k in ids):
                picked=self.one_option(part,prior)  # "Parachute Gold 1 litre" (misheard) to "Gold 1 L or Active 1 L?"
                if picked:
                    ids,remainder,named=[picked],PACK.sub(' ',part,count=1),True
            if len(ids)>1 and phase!='disambiguate' and named and not PACK.search(part) \
                    and not re.search(r'\b(?:bhi|also|another|dusra|naya|new)\b|भी|दूसरा|नया',part):
                inside=[k for k in ids if k in s['cart']]
                if len(inside)==1:
                    ids=inside  # "Livon serum ke 10 kar do" with Livon 50 ml already in the basket: that line
            if not ids and prior and PACK.search(part) and not set(re.findall('[a-z]+',part))&TERMS:
                # "500 ml ke 15" after a Parachute suggestion: look across that brand's packs.
                brand=self.cat.products[prior[0]]['Brand']
                ids,remainder,named=ground(part,self.cat.products,[k for k,v in self.cat.products.items() if v['Brand']==brand])
            offered=s['offered']['sku'] if phase in ('suggestion','cross') and s['offered'] else None
            if len(ids)>1 and offered in ids:
                # "haan, Saffola 3 pack" in reply to a Saffola offer means the offered pack.
                ids=[offered]
            if phase=='disambiguate' and named:
                narrowed = [k for k in ids if k in prior]
                if narrowed:
                    ids = narrowed
                said=PACK.search(part)
                sized=[k for k in ids if said and normalize(self.cat.products[k]['Pack_Size']).replace(' ','')==said[1]+said[2]]
                if len(ids)>1 and len(sized)==1:
                    ids=sized  # "Saffola Oats 500 g": the name narrows to the oats, the size picks one
            if phase in ('quantity','alternative') and len(ids)>1 and s['pending'] and s['pending'][0] in ids:
                ids=s['pending'][:1]  # "Only 1 Saffola Gold 1 L available" - "chalo saffola 1 hi de do": that pack
            if not ids:
                if named or re.search(r'\bp\s*\d+\b',part):
                    s.update(phase='shopping',pending=[],offered=None)
                    s['gave_up']=True  # the rules could not place this turn: the model may be consulted
                    return say(s,'multi')
                s['gave_up']=True  # the rules could not place this turn: the model may be consulted
                return self.unsure(db,s)
            if intent=='packs':
                return say(s,'options',items=', '.join(label(self.cat.products[k]) for k in ids if self.stock(db,s,k)>0) or '0')
            ask=intent if intent in QUESTIONS else carried
            if len(ids)>1 and not named and not ask and phase in ('review','cross') and not re.search(r'\d',part):
                # Nothing in the words chose a product: the basket is context, not a pack question.
                s['gave_up']=True
                return self.unsure(db,s)
            if len(ids)>1:
                s.update(phase='disambiguate',pending=ids,offered=None)
                given=quantity(remainder) if not PACK.search(remainder) and not BOX.search(remainder) else None
                if given:
                    s['carry_qty']=int(given)  # "Make it 15" -> "which pack?" -> "P009" means 15 of P009.
                if ask:
                    s['asking']=ask  # "Price of Livon?" -> "50 ml" should still get a price.
                return hold(i,say(s,'ambiguous',items=', '.join(label(self.cat.products[k]) for k in ids)))
            sku=ids[0]
            p=self.cat.products[sku]
            if ask:
                reply=self.quote(db,s,sku)
                interrupted=s['pending'][0] if phase=='quantity' and s['pending'] else None
                if interrupted and interrupted!=sku:
                    # Answer the side question, then return to the quantity still owed.
                    return reply+' '+say(s,'quantity',name=label(self.cat.products[interrupted]))
                if phase in ('suggestion','cross') and s['offered']:
                    # A question about any product leaves the open offer standing.
                    return reply+' '+self.resume(s)
                # A "yes" to a product question must never confirm an earlier read-back.
                s.update(phase='quantity',pending=[sku],offered=None)
                return reply
            if intent=='remove':
                if sku in s['cart']:
                    del s['cart'][sku]
                    return say(s,'removed',name=label(p))+' '+self.review(s)
                return self.review(s)
            if BOX.search(part):
                s.update(phase='quantity',pending=[sku],offered=None)
                return hold(i,say(s,'boxes'))
            if not named:
                # An unseen product name must never inherit a previously mentioned SKU.
                allowable = set('yes okay ok please send give me i we want need take make change it that the to actually from instead revised revise quantity only just of units unit pieces piece packs pack packet packets bottles bottle sachets more add another kar do de dijiye dena bhej bhejo bhejna bhejdo kardo dedo karo oil tel ke ka ki wala wale wali chahiye bhi sirf haan ji small big large chhota chhoti bada badi those these them okay'.split())
                leftovers = set(re.findall('[a-z]+',remainder)) - allowable
                if leftovers or (not re.search(r'\d',remainder) and phase not in ('disambiguate','quantity')):
                    s['gave_up']=True  # the rules could not place this turn: the model may be consulted
                    return self.unsure(db,s)
            correction = re.search(r'\bfrom\s+\d+\s+to\s+(\d+)\b',remainder)
            if correction:
                remainder = remainder[:correction.start()] + correction[1] + remainder[correction.end():]
            qty=quantity(remainder)
            if qty is None and phase in ('disambiguate','shopping'):
                qty=carried_qty
            asked = PACK.search(remainder)
            if asked:
                # "10 litre" of a 1-litre pack is 10 packs; a volume that does not divide evenly is asked again.
                wanted=Decimal(asked[1])*(1000 if asked[2] in ('litre','kg') else 1)
                size=Decimal(str(volume(p)))
                same_family=(asked[2] in ('ml','litre'))==(p['Pack_Size'].split()[1] in ('ml','litre'))
                if qty is None or not same_family or wanted%size:
                    qty=None
                else:
                    qty=int(wanted/size)
                    converted.append(say(s,'converted',volume=f'{asked[1]} {asked[2]}',qty=qty,name=label(p)))
            if re.search(r'\b(more|extra|another)\b',remainder):
                qty=None  # Ask for the desired total to avoid applying a delta twice.
            if len(parts)>1 and qty is None:
                s.update(phase='shopping',pending=[],offered=None)
                s['gave_up']=True  # the rules could not place this turn: the model may be consulted
                return say(s,'multi')
            s.update(phase='quantity',pending=[sku],offered=None)
            if re.search(r"\b(i have|we have|on hand|left in my|remaining at|in my shop|stock is|running low)\b|स्टॉक कम",t):
                return self.ask_count(s,sku)
            err=self.validate(db,s,sku,qty)
            if err:
                if qty is None and self.stock(db,s,sku)>0 and not re.search(r'\d',remainder):
                    return hold(i,self.ask_count(s,sku))
                return hold(i,err)  # "10 litre means 10 packs" before "only 6 available".
            staged[sku]=qty
            prior=[k for k,v in self.cat.products.items() if v['Product_Name']==p['Product_Name']]
        before=dict(s['cart'])
        s['cart'].update(staged)
        return ' '.join(converted+[self.after_edit(db,s,s['cart']!=before)])
