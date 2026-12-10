"""Corpus-based character n-gram intent retrieval plus deterministic catalog grounding."""
import math
import re
import unicodedata
from collections import Counter

# Keep product identifiers intact across writing systems and speech transcripts.
ALIASES = {
 'parachute': 'পেৰাচুট পেৰাছুট পাৰাচুট প্যারাশুট പാരച്ചൂട്ട് പാരാച്യൂട്ട് പാരച്യൂട്ട ପାରାଚୁଟ ପାରାଚ୍ୟୁଟ ପାରାସୁଟ୍ ପ୍ୟାରାସୁଟ पैराशूट पैराशुट पॅराशूट पाराशूट প্যারাসুট பாராசூட் పారాచూట్ പാരച്യൂട്ട് પેરાશૂટ ಪ್ಯಾರಾಶೂಟ್ ପାରାସୁଟ',
 'saffola': 'চাফোলা ছাফোলা সাফোলা সফোলা സഫോളാ ସଫୋଲା ସାଫୋଲା सफोला सफ़ोला সাফোলা சஃபோலா சபோலா సఫోలా സഫോള સફોલા ಸಫೋಲಾ ସଫୋଲା',
 'gold': 'गोल्ड গোল্ড கோல்ட் గోల్డ్ ഗോൾഡ് ગોલ્ડ ಗೋಲ್ಡ್ ଗୋଲ୍ଡ',
 'oats': 'ओट्स ওটস ஓட்ஸ் ఓట్స్ ഓട്സ് ઓટ્સ ಓಟ್ಸ್ ଓଟ୍ସ',
 'livon': 'লিভোন লিভন ലിവോണ്‍ ലിവോണ്‍ ലിവൺ ଲିଭୋନ ଲିଭନ୍ लिवॉन लिवोन লিভন லிவான் లివాన్ ലിവോൺ લિવોન ಲಿವಾನ್ ଲିଭନ',
 'nihar': 'নিহাৰ নিহাৰ ନିହାର୍ निहार নিহার நிஹார் నిహార్ നിഹാർ નિહાર ನಿಹಾರ್ ନିହାର',
 'ml': 'এমএল মিলিলিটাৰ মিলিলিটার എംഎൽ മി.ലി ମିଲି ଏମଏଲ ମି.ଲି मिली एमएल মিলি மிலி మిలీ મિલી ಮಿಲಿ മില്ലി ମିଲି',
 'litre': 'लीटर लिटर লিটার லிட்டர் లీటర్ લીટર ಲೀಟರ್ ലിറ്റർ ଲିଟର',
 'kg': 'किलो কিলো கிலோ కిలో કિલો ಕಿಲೋ കിലോ କିଲୋ',
 'g': 'ग्राम গ্রাম கிராம் గ్రాము ગ્રામ ಗ್ರಾಂ ഗ്രാം ଗ୍ରାମ',
 'coconut': 'कोकोनट नारियल', 'serum': 'सीरम', 'honey': 'हनी', 'peanut': 'पीनट', 'butter': 'बटर',
 'cream': 'क्रीम', 'gel': 'जेल', 'masala': 'मसाला', 'jasmine': 'जैस्मिन', 'active': 'एक्टिव',
 'box': 'dabba dabbe dabbon dibba dibbe dibbon peti petiyan petiyaan petti petty डिब्बा डिब्बे डब्बा डब्बे पेटी पेटियाँ বাক্স பெட்டி పెట్టెలు બોક્સ ಪೆಟ್ಟಿಗೆ പെട്ടി ବାକ୍ସ',
}
NUMBERS = {
 '1':'এটা এটি ଗୋଟିଏ one ek एक এক ஒன்று ఒకటి એક ಒಂದು ഒന്ന് ଏକ', '2':'দুটা দুটি ଦୁଇଟି ଦୁଇଟା two दो दोन দুই இரண்டு రెండు બે ಎರಡು രണ്ട് ଦୁଇ',
 '3':'তিনিটা তিনটি তিনটা ତିନିଟି ତିନୋଟି three teen तीन তিন மூன்று మూడు ત્રણ ಮೂರು മൂന്ന് ତିନି', '4':'চাৰিটা চারটি ଚାରିଟି four chaar चार চার நான்கு నాలుగు ચાર ನಾಲ್ಕು നാല് ଚାରି',
 '5':'পাঁচটা পাঁচটি ପାଞ୍ଚଟି five paanch पांच पाँच पाच পাঁচ ஐந்து ఐదు પાંચ ಐದು അഞ്ച് ପାଞ୍ଚ', '6':'ছটা ছয়টি ଛଅଟି six chhe छः छह सहा ছয় ஆறு ఆరు છ ಆರು ആറ് ଛଅ',
 '7':'seven saat सात সাত ஏழு ఏడు સાત ಏಳು ഏഴ് ସାତ', '8':'eight aath आठ আট எட்டு ఎనిమిది આઠ ಎಂಟು എട്ട് ଆଠ',
 '9':'nine nau नौ নয় ஒன்பது తొమ్మిది નવ ಒಂಬತ್ತು ഒമ്പത് ନଅ', '10':'দহটা দশটি ଦଶଟି ten das dus दस दहा দশ பத்து పది દસ ಹತ್ತು പത്ത് ଦଶ',
 '11':'eleven gyarah ग्यारह', '12':'twelve dozen darjan barah दर्जन बारह बारा ডজন டஜன் డజను ડઝન ಡಜನ್ ഡസൻ ଡଜନ',
 '13':'thirteen terah तेरह', '14':'fourteen chaudah चौदह', '15':'fifteen पंद्रह पन्द्रह pandrah pandra',
 '16':'sixteen solah सोलह','17':'seventeen satrah सत्रह','18':'eighteen atharah अठारह','19':'nineteen unnees उन्नीस',
 '20':'twenty bees बीस','24':'chaubees चौबीस','25':'pachchees pachees पच्चीस','30':'thirty tees तीस',
 '40':'forty chaalees chalis चालीस','50':'fifty pachaas pachas पचास'
}
PHRASES = {
 'stop':"do not call again|don't call me again|don't call me|dont call me|don't ever call|mujhe call mat|mujhe phone mat|मुझे कॉल मत|मुझे फोन मत|कॉल मत करो|कॉल मत करना|never call me|remove my number|stop calling|do not call|phone mat karna|phone mat karo|call mat karna|call mat karo|dobara phone mat|dobara call mat|फोन मत करना|दोबारा कॉल मत|फोन करू नका|ফোন করবেন না|அழைக்க வேண்டாம்|ફોન ન કરશો|కాల్ చేయవద్దు|ಕರೆ ಬೇಡ|വിളിക്കരുത്|ଫୋନ କରନ୍ତୁ ନାହିଁ|ফোন নকৰিব",
 'wrong':"wrong number|wrong retailer|not the owner|not the named retailer|not my shop|गलत नंबर|गलत दुकान|चुकीचा नंबर|ভুল নম্বর|தவறான எண்|ખોટો નંબર|తప్పు నంబర్|ತಪ್ಪು ಸಂಖ್ಯೆ|തെറ്റായ നമ്പർ|ଭୁଲ ନମ୍ବର",
 'whoami':"who are you|your name|aapka naam|apka naam|aap ka naam|आपका नाम|आप का नाम|who is this|who is calling|who's calling|who is speaking|which company|aap kaun|aap kon|app kaun|app kon|kaun bol raha|kon bol raha|kaun bol rahe|kon bol rahe|kaun ho aap|kon ho aap|kahan se bol|kaha se bol|आप कौन|कौन बोल रहा|कौन बोल रहे|कहाँ से बोल",
 'end':"hang up|cut the call|end the call|phone kaat|phone kat|call kaat|phone rakh|फोन काट|फ़ोन काट|कॉल काट|फोन रख|फ़ोन रख|फोन रखिए|बाय|अलविदा|bye|goodbye",
 'browse':"what else do you have|what else|what do you have|what's new|whats new|anything new|aur kya hai|aur kya kya|aur kya-kya|kya kya hai|kya naya|naya kya|और क्या है|और क्या-क्या|और क्या क्या|क्या-क्या है|क्या क्या है|क्या नया|नया क्या|और कौन सा सामान|और सामान",
 'cancel':"cancel the entire order|cancel the whole order|cancel the full order|cancel the order|cancel my order|cancel the basket|cancel everything|cancel all|cancel it all|no order today|don't place the order|do not place the order|don't want to order|do not want to order|order cancel|order cancel kar do|poora order cancel|pura order cancel|sab cancel|order nahi chahiye|order mat bhejo|order mat bhejna|ऑर्डर कैंसिल|ऑर्डर कैंसल|पूरा ऑर्डर कैंसिल|पूरा ऑर्डर रद्द|ऑर्डर रद्द|सब कैंसिल|ऑर्डर नहीं चाहिए|ऑर्डर मत भेजो|आज ऑर्डर नहीं|don't cancel|do not cancel|cancel mat|cancel nahi|कैंसिल मत|कैंसिल नहीं|रद्द मत",
 'complaint':"complaint|incorrect previous order|wrong quantity|last order was wrong|last order arrived with the wrong quantity|damaged delivery|missing delivery|short delivery|was charged twice|complain|shikayat|maal kam aaya|kam maal aaya|galat maal|galat order aaya|शिकायत|गलत सामान|तक्रार|অভিযোগ|புகார்|ફરિયાદ|ఫిర్యాదు|ದೂರು|പരാതി|ଅଭିଯୋଗ",
 'callback':"call me back|talk tomorrow|talk later|speak later|speak tomorrow|kal baat|baad mein baat|baad me baat|phir baat karte|कल बात करते|कल बात करेंगे|बाद में बात करते|बाद में बात करेंगे|फिर बात करते|कॉल कर लेना|कॉल करना|कॉल कर देना|कॉल कीजिए|कॉल करो|बाद में कॉल|कल कॉल|फोन कर लेना|फ़ोन करना|फ़ोन कर लेना|बिज़ी हूँ|बिजी हूँ|बिजी हूं|बिज़ी हूं|अभी बिज़ी|अभी बिजी|call back|callback|call after|call tomorrow|call later|call me tomorrow|call me later|call me next week|call next week|call me on|i am busy|I'm busy|busy hoon|busy hu|abhi busy|agle hafte|agle week|kal phone|kal call|baad mein phone|baad me phone|baad mein call|baad me call|phone karna|phone kar dena|phone kar lena|phone kar lijiye|phone kijiye|call karna|call kar dena|call kar lena|call kar lijiye|call kijiye|call karo|phone karo|व्यस्त|बाद में|फिर फोन|अगले हफ्ते|अगले हफ़्ते|कल फोन|फोन करना|फोन कर देना|नंतर फोन|পরে ফোন|পিছত ফোন|பிறகு அழை|પછી ફોન|తర్వాత కాల్|ನಂತರ ಕರೆ|പിന്നെ വിളി|ପରେ ଫୋନ",
 'human':"human|इंसान से बात|इन्सान से बात|किसी आदमी से|असली आदमी|सेल्समैन से|मैनेजर से बात|एजेंट से बात|representative|sales rep|speak to a person|agent se baat|insaan se baat|kisi aadmi se baat|salesman se baat|प्रतिनिधि|प्रतिनिधी|প্রতিনিধি|பிரதிநிதி|પ્રતિનિધિ|ప్రతినిధి|ಪ್ರತಿನಿಧಿ|പ്രതിനിധി|ପ୍ରତିନିଧି",
 'discount':"discount|डिस्काउंट|स्कीम|special rate|scheme|extra margin|chhoot|chhut|छूट|सवलत|ছাড়|ரியாயத்து|சலுகை|છૂટ|రాయితీ|ರಿಯಾಯಿತಿ|ഇളവ്|ରିହାତି|ৰেহাই",
 'insight':"competitor|other brand promotion|rival brand|दूसरे ब्रांड|प्रतिस्पर्धी",
 'decline':"not interested|nothing|nothing today|nothing else|kuch nahi|kuchh nahi|aur kuch nahi|कुछ नहीं|और कुछ नहीं|don't need anything|do not need anything|nothing today|fully stocked|stocked up|no thanks goodbye|kuch nahi chahiye|abhi kuch nahi|nahi chahiye abhi|abhi nahi chahiye|अभी नहीं चाहिए|order nahi dena|order nahi karna|order nahi dunga|abhi order nahi|aaj order nahi|ऑर्डर नहीं देना|ऑर्डर नहीं करना|अभी ऑर्डर नहीं|आज ऑर्डर नहीं|नको आहे|কিছু লাগবে না|எதுவும் வேண்டாம்|ઓર્ડર નથી|ఆర్డర్ వద్దు|ಆರ್ಡರ್ ಬೇಡ|ഓർഡർ വേണ്ട|ଅର୍ଡର ଦରକାର ନାହିଁ",
 'summary':"review|बस इतना ही|बस इतना|बस इतना ही चाहिए|read back|readback|checkout|check out|summary|that's all|that is all|place my order|finish order|total batao|total bata do|total kitna|order sunao|order batao|bas itna hi|bas itna|ऑर्डर सुनाओ|कुल बताओ|सारांश|হিসাব|மொத்தம்|કુલ|మొత్తం|ಒಟ್ಟು|ആകെ|ମୋଟ|মুঠ",
 'repeat':"unclear|फिर से बोलिए|दोबारा बोलिए|समझ नहीं आया|could not hear|can't hear|repeat please|samajh nahi aaya|phir se bolo|dobara bolo|सुनाई नहीं|दोहराइए",
 'price':"price|रेट|रेट क्या|क्या रेट|कितने का|कितने की|प्राइस|एमआरपी|cost|mrp|billing rate|how much does|what rate|daam|dam kya|rate kya|kya rate|ka rate|rate batao|kitne ka|kitne ki|keemat|kimat|bhav|भाव|दाम|कीमत|किंमत|দাম|விலை|ભાવ|ధర|ದರ|വില|ଦର",
 'stock':"available|do you have|availability|how many left|in stock|stock status|milega kya|available hai|स्टॉक कितना|उपलब्ध|মজুত|கையிருப்பு|ઉપલબ્ધ|అందుబాటులో|ಲಭ್ಯ|ലഭ്യമാണോ|ଉପଲବ୍ଧ",
 'packs':"pack sizes|which packs|what sizes|catalog|catalogue|pack options|kaun sa pack|kaunsa pack|kaun se pack|कौन से पैक|कौन सा पैक",
 'remove':"remove|drop the|delete|hata do|hatao|hata|nikal do|nikalo|हटा|निकाल|বাদ দিন|நீக்கு|કાઢો|తొలగించు|ತೆಗೆದು|നീക്കൂ|ହଟାନ୍ତୁ",
 'uncertain':"a few|some more|few more than last time|couple more|thoda zyada|thode aur|kuch zyada|thoda aur|थोड़े|कुछ और|कुछ पैक",
}
YES = "yes|kar do|kardo|kar dijiye|karo|laga do|lagado|कर दो|कर दीजिए|करो|लगा दो|ओके|ओके जी|अच्छा|अच्छा जी|सही है|हाँ हाँ|हां जी|यस|yeah|yep|sure|ok|okay|fine|chahiye|chaahiye|ha|haa ji|de do|dedo|de dijiye|bhej do|bhejdo|bhej dijiye|चाहिए|हा|दे दो|दे दीजिए|भेज दो|भेज दीजिए|भेजिए|alright|all right|ok ji|achha|acha|accha|achcha|thik|theek|yes please|that's right|speaking|yes speaking|this is the owner|haan|han|haa|haanji|haan ji|ji haan|ji|bilkul|theek hai|thik hai|बिल्कुल|ठीक है|हाँ जी|हाँ|हां|जी|जी हाँ|जी हां|हो|হ্যাঁ|হয়|ஆம்|ஆமாம்|అవును|ಹೌದು|അതെ|હા|ହଁ".split('|')
NO = "no|नहीं चाहिए|नहीं जी|नहीं नहीं|नो|no thanks|no thank you|skip|skip it|no more|nahi|nahin|nahi chahiye|nahi ji|नहीं|नही|नको|না|নালাগে|இல்லை|కాదు|వద్దు|ಬೇಡ|ಇಲ್ಲ|ഇല്ല|ના|ନା".split('|')
CONFIRM = "confirm|कन्फर्म|कन्फर्म करो|कन्फर्म कर दो|कन्फर्म कर दीजिए|हाँ कन्फर्म|हाँ कन्फर्म कर दीजिए|हां कन्फर्म कर दीजिए|ऑर्डर कन्फर्म|ऑर्डर कन्फर्म कर दो|ऑर्डर पक्का कर दो|पक्का कर दो|ऑर्डर कर दो|ऑर्डर प्लेस कर दो|प्लेस कर दो|confirm order|confirm the order|i confirm|yes confirm|yes confirm the order|place the order|yes place it|place it|go ahead|confirmed|haan confirm kar dijiye|confirm kar do|confirm kar dijiye|confirm karo|haan confirm|order confirm|pakka|pakka kar do|haan pakka|order pakka|पक्का कर दीजिए|पक्का|ऑर्डर पक्का करें|पुष्टि करें|खात्री करा|নিশ্চিত করুন|নিশ্চিত কৰক|உறுதி செய்|ખાતરી કરો|ఖరారు చేయండి|ಖಚಿತಪಡಿಸಿ|ഉറപ്പിക്കുക|ନିଶ୍ଚିତ କରନ୍ତୁ".split('|')

def clean(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC',s).lower().replace('’',"'")).strip(" \t.,!?।;:")

def contains(text, part):
    return re.search(r'(?<!\w)' + re.escape(part) + r'(?!\w)', text) is not None

def ngrams(s):
    s = ' ' + s + ' '
    return Counter(s[i:i+n] for n in (2,3,4) for i in range(len(s)-n+1))

# A wrong or damaged delivery, described rather than named ("2 packet phate hue the",
# "you sent Saffola Active instead of Gold"). "Wrong" alone may be an in-call correction,
# so it counts only next to a word about what was delivered.
DEFECT = re.compile(r"\b(?:damaged?|broken|fut[aei]|phoot[aei]|leak(?:ing|ed|y)?|torn|expired|defective|spoil(?:t|ed)|tampered"
                    r"|phat[aei]|t(?:oo|u)t[aei]|kharab|returned|dented|pichk[aei]|expiry nikal\w*"
                    r"|seal (?:khul[aei]|t(?:oo|u)t[aei]|broken|open)\w*|(?:customer|grahak)\w* (?:ne )?wapas)\b"
                    r"|फट[ाेी]|टूट[ाेी]|फूट[ाेी]|डैमेज|ख़राब|खराब|लीक|सील (?:खुल|टूट)|(?:ग्राहक|कस्टमर)\S* (?:ने )?वापस")
SHORT = re.compile(r"\b(?:kam (?:aay|ay|mil|diy)[aei]|less quantity|(?:received|got|sent) less|short (?:supply|delivered)"
                   r"|not delivered|never (?:arrived|came|delivered)|did(?:n't| not) (?:arrive|come|get delivered)"
                   r"|nahi?n? (?:aay|pahunch|pahuch)[aei])\b|कम (?:आय|मिल)|नहीं (?:आय|पहुँच|पहुंच)")
WRONG = re.compile(r"\b(?:wrong|galat|ghalat|incorrect|instead of|ki jagah|ke bajaye)\b|गलत|की जगह")
DELIVERED = re.compile(r"\b(?:sent|delivered|delivery|received|got|came|arrived|supplied|billed|charged|last time"
                       r"|last order|previous order|aay[aei]|aya|bhej[aei]|mil[aei]|diy[aei]|pichh?l[ie]|pichh?le)\b"
                       r"|आया|आए|आई|भेजा|भेजे|मिला|मिले|पिछली|पिछले")
ORDERED = re.compile(r"\b(?:ordered|order kiya tha|mang(?:a|aya|waya|vaya) tha)\b.*\b(?:got|received|sent|aay[aei]|mil[aei]|bhej[aei])\b")

# "5 मिनट बाद कॉल करें", "1 ghante baad phone karna", "9:30 बजे कॉल करिए": a request to call, often with a time.
CALL_ME = re.compile(r"(?:\bcall|\bphone|कॉल|फोन|फ़ोन)\s*(?:back\s*)?(?:me\s*)?(?:\b(?:kar(?:o|na|en|ein|iye|ie|ijiye)|kijiye|kariye)\b"
                     r"|\bkar\s+(?:do|dena|lena|dijiye|lijiye)\b|करें|करिए|कीजिए|करो|करना|कर\s+(?:दो|देना|लेना|दीजिए|लीजिए))"
                     r"|\d+\s*(?:मिनट|minute|minutes|mins?|घंटे|घंटा|ghante|ghanta|hours?)\s*(?:बाद|baad|later|में|mein)"
                     r"|\bcall me\b|\b(?:after|in)\s+\d+\s*(?:minutes?|mins?|hours?)\b")
# "Do not book a callback yet", "no need to call back", "callback mat karo": a refusal that names the call.
NO_CALL = re.compile(r"\b(?:don'?t|do not|no need to|never|not)\s+(?:(?:book|schedule|arrange|set up|fix|need|want|a|any|the|me|us|to|again)\s+){0,3}"
                     r"(?:call|callback|call back|phone|ring)\b|\bno (?:need (?:for|of) )?(?:a )?(?:call|callback|call back|phone call)\b"
                     r"|\b(?:call|callback|call back|phone)\s+(?:(?:back|me|karne ki)\s+)?(?:mat|nahi|nahin|na|zaroorat nahi|ki zaroorat nahi)\b"
                     r"|(?:कॉल|कॉलबैक|फोन|फ़ोन)\s*(?:बैक\s*)?(?:करने की\s*)?(?:मत|नहीं|ना|ज़रूरत नहीं|जरूरत नहीं)"
                     # mixed script, as speech recognition writes it: "callback की कोई ज़रूरत नहीं"
                     r"|(?:call|callback|call back|कॉल|कॉलबैक|फोन|फ़ोन)\s*(?:बैक\s*)?(?:(?:की|ki|ka|का|करने की|karne ki)\s*)?(?:(?:koi|कोई)\s*)?"
                     r"(?:ज़रूरत|जरूरत|zaroorat|zarurat|jarurat)\s*(?:नहीं|nahi|nahin)")
# "Don't cancel the order", "cancel mat karo": the retailer keeps the draft.
NO_CANCEL = re.compile(r"\b(?:don'?t|do not|not|never|no need to)\s+(?:(?:want to|need to|have to)\s+)?cancel\b"
                       r"|\bcancel\s+(?:(?:the|my|order)\s+)?(?:mat|nahi|nahin|na|not)\b"
                       r"|(?:कैंसिल|कैंसल|रद्द)\s*(?:मत|नहीं|ना)")


# "Don't call me now / today / before 5": refuses this call only, unless the retailer adds again, ever or never.
NOT_NOW = re.compile(r"\b(?:right now|now|today|abhi|aaj|before|until|till)\b|अभी|आज|से पहले")
FOR_GOOD = re.compile(r"\b(?:again|ever|never|anymore|any more|stop calling|remove|dobara|kabhi|phir se)\b|दोबारा|कभी|फिर से|नंबर हटा")


def asks_callback(text):
    """A request to be called later, unless the call itself is refused."""
    if NO_CALL.search(text):
        return False
    return bool(CALL_ME.search(text)) or any(contains(text, p) for p in PHRASES['callback'].split('|'))

# A time or day on its own, as an answer to "shall I call another day?".
WHEN = re.compile(r"\d{1,2}[:.]\d{2}|\d{1,2}\s*(?:बजे|baje|am|pm|o'clock)|\b(?:kal|parso|parson|subah|shaam|sham|dopahar|raat"
                  r"|tomorrow|today|tonight|evening|morning|afternoon|next week|monday|tuesday|wednesday|thursday|friday"
                  r"|saturday|sunday)\b|कल|परसों|सुबह|शाम|दोपहर|रात|अगले हफ्ते|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार")


def complaint_like(text):
    return bool(DEFECT.search(text) or SHORT.search(text) or ORDERED.search(text)
                or (WRONG.search(text) and DELIVERED.search(text)))

# "Same as last time": the retailer wants the history read back, not a guess.
SAME = re.compile(r"\bsame (?:as (?:last time|before|last order|the last order|previous|usual)|order|again|quantity)\b"
                  r"|\b(?:repeat|usual) (?:the |my )?(?:last |previous )?order\b|\bas usual\b"
                  r"|\b(?:pichh?li baar|pichh?le (?:baar|order)|last time) (?:jaisa|jaise|jitna|jitne|wala|wali|wale)\b"
                  r"|\bwahi (?:bhej|de|kar|order)|पिछली बार (?:जैसा|जितना|वाला)")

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
                return self.negated(key, text)
        if CALL_ME.search(text):
            return self.negated('callback', text)
        if complaint_like(text):
            return 'complaint'
        query = self.vector(ngrams(text))
        best = (0,None)
        for (key,_,_), vec in zip(self.docs,self.vectors):
            score = sum(v*query.get(g,0) for g,v in vec.items())
            if score>best[0]:
                best = score,key
        return self.negated(best[1], text) if best[0] >= 0.76 else None

    @staticmethod
    def negated(key, text):
        # Resolve what the retailer is refusing before acting on the word they used.
        if key == 'callback' and NO_CALL.search(text):
            return 'nocallback'
        if key == 'stop' and not FOR_GOOD.search(text) and NOT_NOW.search(text):
            # "Don't call me now, call me tomorrow" is about this call, not every call: no opt-out.
            rest = NOT_NOW.sub(' ', NO_CALL.sub(' ', text))
            return 'callback' if CALL_ME.search(rest) or WHEN.search(rest) else 'decline'
        if key == 'cancel' and NO_CANCEL.search(text):
            return 'keep'
        if key == 'cancel' and not CANCELLING.search(text):
            # "Yes, place the order" sounds like "cancel the order" to word similarity; with no word that
            # cancels or refuses, it is not a cancellation.
            return None
        return key

INDEX = IntentIndex()
WORDS = {v:k for mapping in (ALIASES,NUMBERS) for k,line in mapping.items() for v in line.split()}
WORDS.update({'litres':'litre','liters':'litre','liter':'litre','millilitres':'ml','milliliters':'ml','grams':'g',
              'gram':'g','kilogram':'kg','kilograms':'kg','safola':'saffola','parachut':'parachute','setwet':'set wet'})
CANCELLING = re.compile(r"\b(?:cancel|cancell?ed|radd|no|not|nahi|nahin|nai|mat|don'?t|dont|band|stop|scrap|drop)\b"
                        r"|कैंसिल|कैंसल|रद्द|नहीं|नही|मत|बंद|रद|রদ|বাতিল|ரத்து|રદ|రద్దు|ರದ್ದು|റദ്ദ|ବାତିଲ|বাতিল")


def normalize(text):
    text = clean(text).replace('\u200c','').replace('\u200d','')  # zero-width joiners split Malayalam/Odia words
    # Counters after a numeral: "3টা", "3ଟି", "৩টি" mean 3.
    text = re.sub(r'(\d+)\s*(?:টা|টি|ଟି|ଟା|ടെണ്ണം|எண்ணம்)', r'\1', text)
    for old,new in [('five hundred','500'),('two hundred','200'),('one hundred','100'),('half a dozen','6'),('half dozen','6'),('आधा दर्जन','6'),('a dozen','12'),('set वेट','set wet'),('सेट वेट','set wet'),('एम एल','ml'),('मिलीलीटर','ml'),('coconut oil','coconut'),('aloe vera','aloe')]:
        text = text.replace(old,new)
    text = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    text = re.sub(r'\b(twenty|thirty|forty|fifty)[ -](one|two|three|four|five|six|seven|eight|nine)\b',
                  lambda m:str(int(WORDS[m[1]])+int(WORDS[m[2]])),text)
    text = re.sub(r'\b(\d+|two|three|four|five)\s+dozen\b',lambda m:str(12*int(WORDS.get(m[1],m[1]))),text)
    # Hindi "do"/"दो" is both the number two and the verb ending "give/do" ("bhej do", "kar do").
    # Fuse the verb form so only the numeral survives as a quantity.
    text = re.sub(r'(?<!\S)(kar|de|bhej|bech|daal|dal|hata|nikal|rakh|likh|bata|laga|bhijwa|mangwa)\s+do(?![^\s,.!?।;:])', r'\1do', text)
    text = re.sub(r'(?<!\S)(कर|दे|भेज|बेच|डाल|हटा|निकाल|रख|लिख|बता|लगा|भिजवा|मंगवा|मँगवा)\s+दो(?![^\s,.!?।;:])', r'\1दो', text)
    text = re.sub(r'(?<!\S)do(?=\s+(?:pack|packs|packet|packets|piece|pieces|peti|dabba|bottle|bottles|litre|liter|kg)\b)', '2', text)
    text = re.sub(r'(?<!\S)(ke|ka|ki)\s+do(?!\S)', r'\1 2', text)
    # "the aloe vera one", "that big one": a pronoun, not the number 1.
    text = re.sub(r"\b((?:the|that|this)\s+(?:[\w-]+\s+){1,3}?)one\b(?!\s*(?:litre|liter|ltr|kg|ml|g|gram|grams|pack|packs|packet|packets|piece|pieces|dozen|box|carton))",
                  r'\1', text)
    text = ' '.join(WORDS.get(token,token) for token in re.findall(r"[^\s,!?।;:]+",text))
    # English puts the wanted number first ("make it 20, not 15", "20 instead of 15").
    text = re.sub(r'(?<!\S)(\d+)(\s+(?:packs?|pieces?|units?|bottles?|packets?|of (?:those|these|them|it)))?\s+(?:not|instead of|rather than)\s+\d+(?!\S)',
                  r'\1\2', text)
    text = re.sub(r'(?<!\S)(?:not|instead of)\s+\d+\s+(?:(?:packs?|pieces?|units?|bottles?|packets?)\s+)?(?:but\s+|make it\s+|make\s+)?(?=\d+(?:\s|$))', '', text)
    # Hindi puts it last ("15 ki jagah 20", "10 nahi, 12 kar do"), as does a spoken self-correction ("15, no, 20").
    text = re.sub(r'(?<!\S)\d+\s+(?:ki jagah|ke bajaye|ke bajay|ke badle|की जगह|के बजाय|के बदले)\s+(\d+)(?!\S)', r'\1', text)
    neg = r'(?:nahi|nahin|no|not|नहीं|नही)'
    text = re.sub(rf'(?<!\S){neg}\s+(\d+)\s+{neg}\s+(\d+)(?!\S)', r'\2', text)
    text = re.sub(rf'^{neg}\s+\d+\s+(?=(?:make it|make|change to|change it to|kar|karo|kardo)?\s*\d+(?:\s|$))', '', text)
    text = re.sub(r'(?<!\S)(\d+)\s+(?:nahi|nahin|no|नहीं|नही)\s+(\d+)(?!\S)', r'\2', text)
    # A count turned down, then the wanted one: "8 पैक नहीं चाहिए, 20 पैक रखिए", "8 pack nahi, 20 bhejo".
    text = re.sub(rf'(?<!\S)\d+\s+(?:(?:packs?|packets?|pieces?|पैक)\s+)?{neg}(?:\s+(?:chahiye|chaahiye|chaiye|चाहिए))?\s+(?=.*\d)', '', text)
    return re.sub(r'^(?:nahi|nahin|no|नहीं|नही)\s+(?=\d+\s+\S)', '', text)

PACK = re.compile(r'(?<![\w.])(\d+(?:\.\d+)?)\s*(ml|litre|kg|g)\b',re.I)
TERMS = set("parachute saffola livon set wet nihar gold active coconut jasmine aloe oats masala serum hair gel deodorant cream honey peanut butter naturals".split())
SMALL = re.compile(r'\b(?:small|smaller|smallest|chhota|chota|chhoti|choti|chhote|chote)\b|छोटा|छोटी|छोटे')
LARGE = re.compile(r'\b(?:big|bigger|biggest|large|larger|largest|bada|badi|bade|bara|bari)\b|बड़ा|बड़ी|बड़े|बडा|बडी')
BOTTLE = re.compile(r'\b(?:bottle|bottles|botal)\b|बोतल')

def volume(product):
    """Pack size in ml or g, so packs of one product can be compared."""
    amount, unit = product['Pack_Size'].split()
    return float(amount) * (1000 if unit in ('litre','kg') else 1)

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
    # "Small bottle" / "chhota wala": liquids only for bottles, then the smallest (or largest) pack of each product.
    if pool and BOTTLE.search(text):
        pool = [s for s in pool if products[s]['Pack_Size'].split()[1] in ('ml','litre')] or pool
    for size_word, pick in ((SMALL,min),(LARGE,max)):
        if pool and size_word.search(text):
            groups = {}
            for sku in pool:
                groups.setdefault(products[sku]['Product_Name'],[]).append(sku)
            pool = [pick(group, key=lambda k: volume(products[k])) for group in groups.values()]
            words = words or {'size'}
    pack = PACK.search(text)
    if pack:
        unit = pack[2]
        matching = [s for s in pool if normalize(products[s]['Pack_Size']).replace(' ','') == pack[1]+unit]
        if matching:
            return matching, PACK.sub('',text, count=1), True
        # The workbook explicitly permits a volume request for Saffola Gold in 1 L packs.
        if unit=='litre' and pool and all(products[s]['Product_Name']=='Saffola Gold' for s in pool):
            return [s for s in pool if products[s]['Pack_Size']=='1 litre'], text, True
        # "Haan, 10 litre bhej dena" to a 1-litre offer: a volume, not a pack size. The product must already
        # be known; keep packs that divide it exactly and let the caller convert and say the conversion.
        if len(re.findall(r'\d+(?:\.\d+)?',text))==1:
            wanted = float(pack[1]) * (1000 if unit in ('litre','kg') else 1)
            family = ('ml','litre') if unit in ('ml','litre') else ('g','kg')
            fits = [s for s in pool if products[s]['Pack_Size'].split()[1] in family
                    and wanted > volume(products[s]) and wanted % volume(products[s]) == 0]
            if fits:
                return fits, text, True
        return [],text,True
    return pool,text,bool(words)

def quantity(text):
    tokens = re.findall(r'(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?![\w.])',text)
    if re.search(r'\b(half|quarter|point|minus|negative|hundred|thousand|lakh|dozen)\b|[/½¼]', text):
        return None
    if len(tokens)!=1 or not re.fullmatch(r'\d{1,7}',tokens[0]):
        return None
    return int(tokens[0])
