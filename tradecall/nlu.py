"""Corpus-based character n-gram intent retrieval plus deterministic catalog grounding."""
import math
import re
import unicodedata
from collections import Counter

# Keep product identifiers intact across writing systems and speech transcripts.
ALIASES = {
 'parachute': 'पैराशूट पैराशुट पॅराशूट पाराशूट প্যারাসুট பாராசூட் పారాచూట్ പാരച്യൂട്ട് પેરાશૂટ ಪ್ಯಾರಾಶೂಟ್ ପାରାସୁଟ',
 'saffola': 'सफोला सफ़ोला সাফোলা சஃபோலா சபோலா సఫోలా സഫോള સફોલા ಸಫೋಲಾ ସଫୋଲା',
 'gold': 'गोल्ड গোল্ড கோல்ட் గోల్డ్ ഗോൾഡ് ગોલ્ડ ಗೋಲ್ಡ್ ଗୋଲ୍ଡ',
 'oats': 'ओट्स ওটস ஓட்ஸ் ఓట్స్ ഓട്സ് ઓટ્સ ಓಟ್ಸ್ ଓଟ୍ସ',
 'livon': 'लिवॉन लिवोन লিভন லிவான் లివాన్ ലിവോൺ લિવોન ಲಿವಾನ್ ଲିଭନ',
 'nihar': 'निहार নিহার நிஹார் నిహార్ നിഹാർ નિહાર ನಿಹಾರ್ ନିହାର',
 'ml': 'मिली एमएल মিলি மிலி మిలీ મિલી ಮಿಲಿ മില്ലി ମିଲି',
 'litre': 'लीटर लिटर লিটার லிட்டர் లీటర్ લીટર ಲೀಟರ್ ലിറ്റർ ଲିଟର',
 'kg': 'किलो কিলো கிலோ కిలో કિલો ಕಿಲೋ കിലോ କିଲୋ',
 'g': 'ग्राम গ্রাম கிராம் గ్రాము ગ્રામ ಗ್ರಾಂ ഗ്രാം ଗ୍ରାମ',
 'box': 'डिब्बे डब्बे पेटी বাক্স பெட்டி పెట్టెలు બોક્સ ಪೆಟ್ಟಿಗೆ പെട്ടി ବାକ୍ସ',
}
NUMBERS = {
 '1':'one ek एक এক ஒன்று ఒకటి એક ಒಂದು ഒന്ന് ଏକ', '2':'two दो दोन দুই இரண்டு రెండు બે ಎರಡು രണ്ട് ଦୁଇ',
 '3':'three teen तीन তিন மூன்று మూడు ત્રણ ಮೂರು മൂന്ന് ତିନି', '4':'four chaar चार চার நான்கு నాలుగు ચાર ನಾಲ್ಕು നാല് ଚାରି',
 '5':'five paanch पांच पाँच पाच পাঁচ ஐந்து ఐదు પાંચ ಐದು അഞ്ച് ପାଞ୍ଚ', '6':'six chhe छः छह सहा ছয় ஆறு ఆరు છ ಆರು ആറ് ଛଅ',
 '7':'seven सात সাত ஏழு ఏడు સાત ಏಳು ഏഴ് ସାତ', '8':'eight आठ আট எட்டு ఎనిమిది આઠ ಎಂಟು എട്ട് ଆଠ',
 '9':'nine नौ নয় ஒன்பது తొమ్మిది નવ ಒಂಬತ್ತು ഒമ്പത് ନଅ', '10':'ten das दस दहा দশ பத்து పది દસ ಹತ್ತು പത്ത് ଦଶ',
 '11':'eleven ग्यारह', '12':'twelve dozen दर्जन बारह बारा ডজন டஜன் డజను ડઝન ಡಜನ್ ഡസൻ ଡଜନ',
 '13':'thirteen तेरह', '14':'fourteen चौदह', '15':'fifteen पंद्रह पन्द्रह pandrah',
 '16':'sixteen सोलह','17':'seventeen सत्रह','18':'eighteen अठारह','19':'nineteen उन्नीस','20':'twenty बीस',
 '24':'चौबीस','25':'पच्चीस','30':'thirty तीस','40':'forty चालीस','50':'fifty पचास'
}
PHRASES = {
 'stop':"do not call again|don't call me again|never call me|remove my number|stop calling|do not call|फोन मत करना|दोबारा कॉल मत|फोन करू नका|ফোন করবেন না|அழைக்க வேண்டாம்|ફોન ન કરશો|కాల్ చేయవద్దు|ಕರೆ ಬೇಡ|വിളിക്കരുത്|ଫୋନ କରନ୍ତୁ ନାହିଁ|ফোন নকৰিব",
 'wrong':"wrong number|wrong retailer|not the owner|not the named retailer|not my shop|गलत नंबर|गलत दुकान|चुकीचा नंबर|ভুল নম্বর|தவறான எண்|ખોટો નંબર|తప్పు నంబర్|ತಪ್ಪು ಸಂಖ್ಯೆ|തെറ്റായ നമ്പർ|ଭୁଲ ନମ୍ବର",
 'complaint':"complaint|incorrect previous order|wrong quantity|last order was wrong|last order arrived with the wrong quantity|damaged delivery|missing delivery|short delivery|was charged twice|शिकायत|गलत सामान|तक्रार|অভিযোগ|புகார்|ફરિયાદ|ఫిర్యాదు|ದೂರು|പരാതി|ଅଭିଯୋଗ",
 'callback':"call me back|call back|callback|call after|call tomorrow|call later|i am busy|I'm busy|व्यस्त|बाद में|फिर फोन|नंतर फोन|পরে ফোন|পিছত ফোন|பிறகு அழை|પછી ફોન|తర్వాత కాల్|ನಂತರ ಕರೆ|പിന്നെ വിളി|ପରେ ଫୋନ",
 'human':"human|representative|sales rep|speak to a person|agent se baat|प्रतिनिधि|प्रतिनिधी|প্রতিনিধি|பிரதிநிதி|પ્રતિનિધિ|ప్రతినిధి|ಪ್ರತಿನಿಧಿ|പ്രതിനിധി|ପ୍ରତିନିଧି",
 'discount':"discount|special rate|scheme|extra margin|छूट|सवलत|ছাড়|ரியாயத்து|சலுகை|છૂટ|రాయితీ|ರಿಯಾಯಿತಿ|ഇളവ്|ରିହାତି|ৰেহাই",
 'insight':"competitor|other brand promotion|rival brand|दूसरे ब्रांड|प्रतिस्पर्धी",
 'decline':"not interested|no order today|don't need anything|do not need anything|nothing today|fully stocked|stocked up|no thanks goodbye|अभी नहीं चाहिए|ऑर्डर नहीं चाहिए|नको आहे|কিছু লাগবে না|எதுவும் வேண்டாம்|ઓર્ડર નથી|ఆర్డర్ వద్దు|ಆರ್ಡರ್ ಬೇಡ|ഓർഡർ വേണ്ട|ଅର୍ଡର ଦରକାର ନାହିଁ",
 'summary':"review|read back|readback|checkout|check out|summary|that's all|that is all|place my order|finish order|ऑर्डर सुनाओ|कुल बताओ|सारांश|হিসাব|மொத்தம்|કુલ|మొత్తం|ಒಟ್ಟು|ആകെ|ମୋଟ|মুঠ",
 'repeat':"unclear|could not hear|can't hear|repeat please|सुनाई नहीं|दोहराइए",
 'price':"price|cost|mrp|billing rate|how much does|what rate|भाव|दाम|कीमत|किंमत|দাম|விலை|ભાવ|ధర|ದರ|വില|ଦର",
 'stock':"available|do you have|availability|how many left|in stock|stock status|स्टॉक कितना|उपलब्ध|মজুত|கையிருப்பு|ઉપલબ્ધ|అందుబాటులో|ಲಭ್ಯ|ലഭ്യമാണോ|ଉପଲବ୍ଧ",
 'packs':"pack sizes|which packs|what sizes|catalog|catalogue|pack options|कौन से पैक|कौन सा पैक",
 'remove':"remove|drop the|delete|हटा|निकाल|বাদ দিন|நீக்கு|કાઢો|తొలగించు|ತೆಗೆದು|നീക്കൂ|ହଟାନ୍ତୁ",
 'uncertain':"a few|some more|few more than last time|couple more|थोड़े|कुछ और|कुछ पैक",
}
YES = "yes|yeah|yep|sure|ok|okay|yes please|that's right|speaking|yes speaking|this is the owner|haan|han|हाँ|हां|जी|जी हाँ|जी हां|हो|হ্যাঁ|হয়|ஆம்|ஆமாம்|అవును|ಹೌದು|അതെ|હા|ହଁ".split('|')
NO = "no|no thanks|no thank you|skip|skip it|no more|nahi|नहीं|नही|नको|না|নালাগে|இல்லை|కాదు|వద్దు|ಬೇಡ|ಇಲ್ಲ|ഇല്ല|ના|ନା".split('|')
CONFIRM = "confirm|confirm order|confirm the order|i confirm|yes confirm|yes confirm the order|place the order|yes place it|place it|go ahead|confirmed|haan confirm kar dijiye|पक्का कर दीजिए|पक्का|ऑर्डर पक्का करें|पुष्टि करें|खात्री करा|নিশ্চিত করুন|নিশ্চিত কৰক|உறுதி செய்|ખાતરી કરો|ఖరారు చేయండి|ಖಚಿತಪಡಿಸಿ|ഉറപ്പിക്കുക|ନିଶ୍ଚିତ କରନ୍ତୁ".split('|')

def clean(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC',s).lower().replace('’',"'")).strip(" \t.,!?।;:")

def contains(text, part):
    return re.search(r'(?<!\w)' + re.escape(part) + r'(?!\w)', text) is not None

def ngrams(s):
    s = ' ' + s + ' '
    return Counter(s[i:i+n] for n in (2,3,4) for i in range(len(s)-n+1))

class IntentIndex:
    """Nearest training utterance by TF-IDF cosine. Low similarity abstains."""
    def __init__(self):
        self.docs = [(k,clean(p),ngrams(clean(p))) for k,phrases in PHRASES.items() for p in phrases.split('|')]
        df = Counter(g for _,_,row in self.docs for g in row)
        self.idf = {g: math.log((len(self.docs)+1)/(n+1))+1 for g,n in df.items()}
        self.vectors = [self.vector(row) for _,_,row in self.docs]

    def vector(self, counts):
        values = {g:n*self.idf[g] for g,n in counts.items() if g in self.idf}
        norm = math.sqrt(sum(v*v for v in values.values())) or 1
        return {g:v/norm for g,v in values.items()}

    def predict(self, text):
        for key, phrase, _ in self.docs:
            if contains(text,phrase):
                return key
        query = self.vector(ngrams(text))
        best = (0,None)
        for (key,_,_), vec in zip(self.docs,self.vectors):
            score = sum(v*query.get(g,0) for g,v in vec.items())
            if score>best[0]:
                best = score,key
        return best[1] if best[0] >= 0.76 else None

INDEX = IntentIndex()
WORDS = {v:k for mapping in (ALIASES,NUMBERS) for k,line in mapping.items() for v in line.split()}
WORDS.update({'litres':'litre','liters':'litre','liter':'litre','millilitres':'ml','milliliters':'ml','grams':'g',
              'gram':'g','kilogram':'kg','kilograms':'kg','safola':'saffola','parachut':'parachute','setwet':'set wet'})
def normalize(text):
    text = clean(text)
    for old,new in [('five hundred','500'),('two hundred','200'),('one hundred','100'),('half a dozen','6'),('half dozen','6'),('आधा दर्जन','6'),('a dozen','12'),('set वेट','set wet'),('सेट वेट','set wet'),('एम एल','ml'),('मिलीलीटर','ml'),('coconut oil','coconut'),('aloe vera','aloe')]:
        text = text.replace(old,new)
    text = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    text = re.sub(r'\b(twenty|thirty|forty|fifty)[ -](one|two|three|four|five|six|seven|eight|nine)\b',
                  lambda m:str(int(WORDS[m[1]])+int(WORDS[m[2]])),text)
    text = re.sub(r'\b(\d+|two|three|four|five)\s+dozen\b',lambda m:str(12*int(WORDS.get(m[1],m[1]))),text)
    return ' '.join(WORDS.get(token,token) for token in re.findall(r"[^\s,!?।;:]+",text))

PACK = re.compile(r'(?<![\w.])(\d+(?:\.\d+)?)\s*(ml|litre|kg|g)\b',re.I)
TERMS = set("parachute saffola livon set wet nihar gold active coconut jasmine aloe oats masala serum hair gel deodorant cream honey peanut butter naturals".split())
def ground(text, products, prior=None):
    """Return matching SKUs and remaining utterance after removing pack specifications."""
    code = re.findall(r'\bp\s*0\d{2}\b',text)
    ids = [c.replace(' ','').upper() for c in code]
    if ids:
        return [i for i in dict.fromkeys(ids) if i in products], re.sub(r'\bp\s*0\d{2}\b','',text), True
    words = set(re.findall('[a-z]+',text)) & TERMS
    pool = list(products) if words else list(prior or [])
    for word in words:
        pool = [sku for sku in pool if word in normalize(products[sku]['Product_Name']).split()]
    pack = PACK.search(text)
    if pack:
        unit = pack[2]
        matching = [s for s in pool if normalize(products[s]['Pack_Size']).replace(' ','') == pack[1]+unit]
        if matching:
            return matching, PACK.sub('',text, count=1), True
        # The workbook explicitly permits a volume request for Saffola Gold in 1 L packs.
        if unit=='litre' and pool and all(products[s]['Product_Name']=='Saffola Gold' for s in pool):
            return [s for s in pool if products[s]['Pack_Size']=='1 litre'], text[:pack.start()]+pack[1]+text[pack.end():],True
        return [],text,True
    return pool,text,bool(words)

def quantity(text):
    tokens = re.findall(r'(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?![\w.])',text)
    if re.search(r'\b(half|quarter|point|minus|negative|hundred|thousand|lakh|dozen)\b|[/½¼]', text):
        return None
    if len(tokens)!=1 or not re.fullmatch(r'\d{1,7}',tokens[0]):
        return None
    return int(tokens[0])
