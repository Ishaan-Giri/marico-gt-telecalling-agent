# Demo run sheet

A 10–15 minute live demonstration: one complete order, then the three surprise scenarios the panel draws. Every line below has been run through the agent and gives the result shown.

## Before the panel arrives

1. Stop any running server, delete `.runtime/desk.sqlite3*` to reset stock and orders, then run `python3 app.py`. For Sarvam voice, the key must be in `.env` (see the README); the server prints “Sarvam speech: on”.
2. Open http://127.0.0.1:8787 in Chrome. Allow the microphone when asked.
3. Choose **R002 · Modern Kirana Store** (Lucknow, Hindi, distributor D001). R001, the outlet named in the brief, is on the do-not-call list. Selecting it and pressing Start call shows the refusal, which is worth a few seconds in the demo.
4. With Sarvam voice selected, the call is hands-free: speak after each agent reply, then pause. Keep the reply box in view: if the microphone, network or Sarvam fails, type the same line.

Each scenario below starts with a new call to R002 and the reply "haan ji boliye" to the greeting. You can speak the lines or type them.

## 1. A complete order (about 3 minutes)

| Retailer says | Agent does |
|---|---|
| *(Start call)* | Greets in Hindi as an automated assistant and asks whether it's Modern Kirana Store |
| haan bataiye, parachute ka stock thoda kam hai | Verifies the outlet, gives the outlet's last Parachute purchase as context (Aloe Vera 200 ml, 9 packs, 42 days ago) and asks how many this time, as in the brief's dialogue. If the retailer only says “haan ji”, it asks what is running low; “aap hi bata do” gets a suggestion with a count |
| 500 ml ke 15 aur 200 ml ke 10 de dijiye | Adds Parachute Coconut Oil 500 ml × 15 and 200 ml × 10. Offers one cross-sell: Saffola Active 1 litre × 3 |
| haan, saffola 3 pack bhej do | Adds the offered Saffola Active × 3, then reads back every line and the total (₹3,948) |
| haan confirm kar dijiye | Places the order and gives the order ID |

**Point out:**

- The basket fills as the retailer speaks.
- The download link gives the distributor JSON: retailer, distributor, SKU, quantity, value and confirmation status.
- The Order register lists the order. The Product catalogue shows D001 stock reduced.

## 2. Surprise scenarios

### Retailer switches from Hindi to English

| Retailer says | Agent does |
|---|---|
| Parachute 500 ml ke 6 pack | Adds 6 packs and offers Saffola Active |
| Can we talk in English please? | “We can continue in English.” Then it repeats the open Saffola offer in English, so nothing is lost |
| No | Reads back the order in English, ₹1,056 |
| Yes, confirm | Order placed |

One English sentence on its own doesn't switch the call, because Hindi speakers mix in English. Two in a row, or asking for English, does.

### Retailer asks for an out-of-stock product

| Retailer says | Agent does |
|---|---|
| Livon serum 100 ml ke 3 pack | “Livon Serum 100 ml अभी आपके वितरक के पास स्टॉक में नहीं है” (out of stock with your distributor). Offers Livon Serum 50 ml, which is in stock |
| haan, 50 ml ke 3 pack de do | Adds Livon Serum 50 ml × 3 |
| nahi | Declines the cross-sell. Read-back, ₹252 |
| confirm | Order placed |

For a quantity above stock, say “Saffola Active 1 litre ke 10 pack”. Only 6 are available, the agent says so, and “6 pack de do” is accepted.

### Retailer complains about an incorrect previous order

| Retailer says | Agent does |
|---|---|
| Pichhle order mein galat maal aaya tha | Logs the complaint and names the last order on record (Parachute Coconut Oil 200 ml × 3, 16 days ago). Then it returns to its recommendation instead of ending the call |
| Parachute 500 ml ke 6 pack | The order continues |
| nahi | Read-back |
| haan | Order placed |

**Point out:** the Follow-ups page holds the complaint with the retailer's words and the linked last order.

### Retailer changes a quantity midway

| Retailer says | Agent does |
|---|---|
| Parachute 500 ml ke 10 pack | Adds 10 |
| nahi | Read-back at 10 packs, ₹1,760 |
| nahi 10 nahi, 12 kar do | Changes only that line to 12 and reads back again (₹2,112). Any earlier confirmation is void |
| haan | Order placed for 12 |

“Actually make it 15”, “make it 20, not 15”, “20 instead of 15”, “15 ki jagah 20 kar do”, “500 ml 15 kar do” and “दस नहीं, बारह कर दो” also work. In English the wanted number comes first; in Hindi it comes last. Repeating the same quantity is read back without claiming an update.

### Retailer asks for 10 boxes instead of 10 pieces

| Retailer says | Agent does |
|---|---|
| Parachute 500 ml ke 10 box | Explains that it doesn't have a box conversion and asks how many individual packs. Nothing is added |
| 10 pieces | Adds 10 packs |

“10 dabbe”, “2 peti” and “10 cartons” get the same question. A volume is different: “haan, 5 litre bhej dena” to the Saffola Active 1 litre offer is converted and said aloud (“5 litre यानी Saffola Active 1 litre के 5 पैक”) before it is added.

The workbook gives no pack-per-box figure, so guessing would risk a wrong order. Learning the conversion from distributor data is in the roadmap.

### Retailer refuses an order but agrees to a callback

| Retailer says | Agent does |
|---|---|
| Abhi kuch nahi chahiye, agle hafte phone karna | Records the callback and ends the call. No order is created |

Or over two turns:

| Retailer says | Agent does |
|---|---|
| Abhi kuch nahi chahiye | “कोई बात नहीं। क्या मैं किसी और दिन दोबारा कॉल करूँ?” Offers one callback instead of hanging up |
| haan, agle hafte phone karna | Records the callback and ends the call. No order is created |

A second “nahi” ends the call with no task. “Phone mat karna” (don't call) ends it at once and blocks the outlet.

**Point out:** the Follow-ups page holds a callback task with the retailer's words. If the retailer had already started a basket, the task would include it.

## If something goes wrong

| Problem | What to do |
|---|---|
| Microphone not working or no network | Type the line in the reply box. The agent behaves the same |
| No Hindi voice in Chrome | Switch the voice menu or rely on the transcript. Where eSpeak NG is installed, the server voice plays instead |
| “This retailer has opted out” | An earlier demo said “don't call again”. Reset the database (step 1) or use another outlet |
| “Call has changed” | Two tabs replied to the same call. Refresh the page |

## Questions the panel may ask

- **Where's the AI?** The agent interprets free speech in 11 languages, including Hinglish numbers, sizes and corrections. It ranks products from purchase history and picks one cross-sell per call. Prices, stock and order commitment stay deterministic on purpose, so the agent can never invent a price or place an unconfirmed order. With a Sarvam key, a language model (sarvam-105b) reads turns the rules can't parse and names a structured action that the rules then validate. On 12 held-out conversations nobody on the team had read, it raised fully correct calls from 2 to 4 with no wrong orders, and it can never place an order itself.
- **How do you know it works?** `python -B -m unittest discover -s tests -v` runs 233 tests in about 35 seconds, including all 19 workbook scenarios and 20 retailer wordings found in our own review that earlier tests missed.
- **What does it cost?** ₹0 without a key, or about ₹3–4 per call with Sarvam voice. D and E estimate ₹4–13 per 3-minute call in production, against about ₹19.50 for a human telecaller.
