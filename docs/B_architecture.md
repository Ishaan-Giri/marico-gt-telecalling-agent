# B. Product and technology architecture

The prototype is a working call desk. An operator selects a retailer, the agent places a simulated outbound call, and the retailer can speak or type. The agent verifies the outlet, recommends from purchase history, answers price and pack questions, captures a stock-checked order, reads it back, and writes a distributor-ready order record once the retailer confirms.

The prototype runs on Python’s standard library and the speech features built into Chrome, so it needs no account or key. Optionally, with a Sarvam AI key, speech recognition and the agent’s voice switch to Sarvam’s Indian-language models. That costs about ₹3–4 per demo call. Understanding, pricing, stock and order logic are the same either way.

## How one retailer turn flows

1. **Voice in.** With a Sarvam key, the console records until the retailer pauses. Sarvam Saaras v4 transcribes the audio with language auto-detection, so a Hindi call still hears “Can we talk in English?”, and with Marico brand names as key terms. Without a key, Chrome’s speech recognition works in the call language (hi-IN, ta-IN, en-IN and so on). Typed replies follow the same path. A local English recogniser (PocketSphinx) is an offline alternative.
2. **Understanding.** The agent splits the turn into parts, so one sentence can carry an order and a question. It identifies intent: order line, correction, removal, price or stock question, decline, callback, complaint, opt-out, language switch, confirmation or unclear speech. It then resolves product, pack size and quantity against the catalogue. When the rules cannot place a turn (an unknown wording, not unclear audio) and a Sarvam key is set, a language model (Sarvam’s sarvam-105b, reasoning off) reads the turn with the last few lines and the basket, and names one structured action: an order line, yes, a price question, a callback and so on. That action is turned into a plain phrase the rules already understand, and the rules process it exactly as if the retailer had said it.
3. **Decision.** The application checks the SKU, whole-pack quantity, minimum order quantity and the stock held by the retailer’s mapped distributor. It updates the basket only for an explicit order, correction or removal. It never guesses: if more than one SKU fits, it asks.
4. **Reply.** The reply is built from a template in the call language, filled with catalogue and basket facts. Every price, quantity and total therefore comes from the data, never from free text.
5. **Voice out.** With a Sarvam key, a Sarvam Bulbul voice speaks the reply in the call language. The server keeps a websocket to Sarvam open and relays audio to the browser as it is generated, so speech starts in about 1–2 seconds instead of after the whole reply is synthesised (10–17 s for a read-back, measured). Otherwise Chrome reads it aloud, or a server-side voice (eSpeak NG) does when the browser has none.
6. **Order.** After an explicit confirmation of the read-back, the application rechecks stock, deducts it and stores the order as JSON for the distributor.

## Components

| Layer | Prototype choice | Why |
|---|---|---|
| Voice interface | Browser call console: microphone, playback, typed replies, live transcript and basket | Two-way voice with nothing to install. Typed input is the fallback if a microphone or network fails. |
| Speech-to-text | Sarvam Saaras v4 when a key is set (hands-free, pause-detected turns); otherwise Chrome Web Speech API in the call’s locale (11 configured; Chrome’s coverage varies by language); optional offline English recogniser | Free, supports the major Indian languages, and runs while the retailer speaks. |
| Text-to-speech | Sarvam Bulbul v3 when a key is set (10 of the 11 languages; not Assamese), streamed; the whole-reply request is the fallback; otherwise Chrome speech synthesis, with eSpeak NG as fallback | Sarvam gives natural Indian voices. The free path works anywhere, but voice availability varies by device. |
| Language understanding | Rule-based interpreter: phrase lists in 11 languages plus romanised Hindi, number words, size words (“chhota”, “bada pack”), TF-IDF similarity for near-matches. With a model key, a language model (Sarvam’s sarvam-105b by default; Gemini as a tested alternative) for turns the rules cannot parse, and for compound turns that say several things at once (“4 bachi hain, 6 aur bhej do, aur pichhli baar Gold ki jagah Active aaya tha”): the model gets the last few lines, the basket and the open question, and lists every action | Rules are deterministic, testable and free, and handle most turns. The model covers wordings nobody wrote a rule for. It never speaks to the retailer, never changes the basket directly and can never place an order: a confirmation it reads earns a fresh read-back. It is asked outside the database lock, and if it fails or is unsure the rules’ own reply stands. Every product and number it reads must come from the retailer’s words or the open question: a product named only in a complaint is not an order, and when no product is named the agent asks “6 packs of which product?” rather than guessing. |
| Conversation logic | State machine: identity, suggestion, shopping, quantity, disambiguation, cross-sell, read-back, closed. Unfinished questions persist through interruptions. | Lets the retailer interrupt, correct or ask a side question without losing the order in progress. |
| Recommendation engine | Purchase-history ranking with stock filter, quantity formula and a single cross-sell rule (see C) | Explainable to a sales manager and checkable against the workbook. |
| Data integration | Reads the supplied Excel workbook directly; SQLite holds stock, calls, orders and follow-up tasks | One file, no database server. |
| Order output | JSON order record (below), downloadable from the console | Ready to post to a distributor management system. |

Languages: the agent speaks all 10 workbook languages plus English. It starts in the outlet’s preferred language. It switches when the retailer asks, or after two consecutive English sentences, because a single English sentence is normal code-mixing.

## Order record

```json
{
  "schema_version": "1.0",
  "order_id": "GT-3F2A9C1B7D40",
  "call_id": "…",
  "retailer_id": "R002",
  "distributor_id": "D001",
  "confirmed_at": "2026-12-08T17:42:10+05:30",
  "confirmation_status": "confirmed",
  "confirmation_text": "haan confirm kar dijiye",
  "currency": "INR",
  "lines": [
    {"sku": "P001", "product": "Parachute Coconut Oil", "pack": "500 ml", "unit": "piece",
     "quantity": 15, "unit_price_inr": 176, "line_value_inr": 2640}
  ],
  "order_value_inr": 2640,
  "source": "simulated_telecall",
  "oms_status": "ready_for_export"
}
```

Prices are the workbook’s distributor billing prices. MRP is quoted only as reference.

## Safeguards built into the prototype

- **No order without a read-back.** Confirmation is accepted only directly after the agent has read back every line and the total. Any later change, however small, triggers a fresh read-back.
- **Stock cannot be overdrawn.** Stock is rechecked and deducted in the same database transaction as the order is written, and the database rejects negative stock. In a test, two calls confirming the last units at the same moment produce exactly one order.
- **No duplicate orders.** Every retailer turn carries a unique token, so a retried confirmation (for example after a dropped connection) returns the original result instead of placing a second order.
- **Uncertain speech is not trusted.** A transcript with low recognition confidence is never acted on. The agent asks again, and after three unclear turns it hands the call to a person.
- **Contact rules.** Calls start only inside the outlet’s preferred window. Do-not-call outlets and anyone who opts out during a call are blocked from future calls. A wrong-number answer ends the call before any purchase history is mentioned. If who is listening is unclear, even after a yes (“Yes, I work next door”, “the shop opposite”, “padosi hoon”, “shayad”), or only the language model heard a yes, the agent asks one direct question (“Is this Modern Kirana Store itself? Please say yes or no.”) and says nothing about the outlet until the retailer’s own plain yes; a no ends the call, and a second unclear answer gets only a callback offer.

## Testing

240 automated tests (208 conversation, 28 of them for the language-model fallback and model-first mode with a stand-in model; 32 for Sarvam speech, voice streaming, key loading and choosing the model provider, against local stand-ins) run in about 35 seconds with `python -B -m unittest discover -s tests -v`. They cover all 19 workbook scenarios, ten interruption scenarios in English, Hindi and Hinglish, the brief’s sample dialogue, the order safeguards above, and 20 wordings found in an internal review (romanised box words, “make it 20, not 15”, described complaints, refusal then callback, volumes such as “10 litre”, “same as last time”, “not 7 packs”, a question and a yes in one breath, “don’t call me”, “cancel it and call me tomorrow”, “I’ll confirm once the owner approves”). Every test also checks that the agent says the basket was updated only when it changed. The tests measure the behaviour they were written for. How the agent handles wordings nobody has tried yet is measured separately, on held-out conversations. On a held-out set of 12 retailer conversations written by someone else and never read during development, rules alone end 2 of 12 cases in exactly the expected state (orders, lines, total and follow-up tasks); rules plus the model end 4 of 12. Follow-up tasks are right in 12 of 12 instead of 9. Neither places a wrong order. Model calls took 0.36 s on average (0.48 s at most). Gemini on the same set: gemini-2.5-flash matched the 4/12 only with a 10 s budget (5.5 s mean, too slow for a call) and scored 2/12 within the live 3 s budget; gemini-2.5-flash-lite was fast (0.3 s) but no better than rules alone. Sarvam stays the default. On 30 simulated retailers (a model plays each one with a hidden goal, `tools/simulate_retailers.py`) the default completes 12 of 30 exactly, rules alone 5 and model-first 8, with no wrong orders in any mode; model-first made three times the model calls, so the model stays a fallback.

## Production architecture for 500,000 outlets a day

The prototype’s split stays the same at scale: understanding can become more flexible, but prices, stock, basket changes and order commitment stay under application control. What changes is the plumbing around it.

| Layer | Prototype | Production |
|---|---|---|
| Calling | Browser, simulated | Telephony provider with Indian numbers, consented outbound calling, DND-registry checks |
| Speech | Chrome, free | Streaming speech-to-text and text-to-speech services tuned for Indian languages and code-mixed speech, with a per-minute cost |
| Understanding | Rules | Rules for the high-volume patterns, plus a hosted language model for wordings the rules miss. The model only proposes structured requests; the application still validates every one. |
| Data | Workbook snapshot | Live feeds from the distributor management system for stock and prices; retailer master and purchase history from the sales data warehouse |
| Orders | JSON file | API push to the distributor system, with acknowledgement and retry |
| Operations | One SQLite file | Horizontally scaled call workers, shared database, queue for scheduled calls and callbacks, monitoring dashboards |

**Capacity.** The workbook’s calling windows set the peak. 40 of the 100 outlets prefer 17:00–19:00. If that holds across 500,000 outlets, about 200,000 calls fall in those two hours. At an assumed 3 minutes per connected call, that is about 5,000 simultaneous calls at the evening peak, against an all-day average of about 2,800 over the 10:00–19:00 span. Unanswered calls and retries add to this. Spreading non-urgent calls into quieter windows is the main lever for keeping telephony and speech capacity down. Costs and rollout stages are in D and E.
