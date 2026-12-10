# E. Future roadmap

This section sets out what it would take to move from the working prototype to a production service. Each stage has an owner and exit criteria, ending with 500,000 outlets called in a day.

The principle stays the same at every stage. Understanding the retailer can become more flexible, but prices, stock, basket changes and order commitment stay under application control and are tested on every release.

## Where the prototype stands (9 December 2026)

| Built and tested | Not yet done |
|---|---|
| End-to-end call in the browser: verification, recommendation, order capture, read-back, confirmation, distributor JSON | Real phone calls (the calls are simulated) |
| 11 languages, with romanised Hindi (Hinglish) and code-mixing | Accuracy of speech recognition in shops, which hasn't been measured |
| 206 automated conversation tests (238 in all), including all 19 workbook scenarios, 10 interruption cases in three language varieties, more than 48 wordings from internal and independent reviews, and lines from live calls. A language-model fallback for unparsed turns, scored on 12 held-out conversations: 4 of 12 fully correct against 2 for rules alone, no wrong orders; Gemini 2.5 Flash matched that only at 5.5 s a call, too slow for a live call. On 30 simulated retailers: 12 of 30 exactly right against 5 for rules alone and 8 with the model reading first | Most held-out calls still do not end in the expected order; a larger held-out set is needed to see why without overfitting to these 12 |
| Optional Sarvam speech-to-text and voices, hands-free turn-taking, with automatic fallback to the free path (tested against a stand-in API) | Sarvam accuracy and delay measured on real shop audio |
| Stock, duplicate-order and confirmation safeguards | Live stock and prices from a distributor system |
| Follow-up tasks for callbacks, complaints, discount requests and handoffs | Scheduling callbacks at the time the retailer asked for |

## Rollout stages

| Stage | Timing | Scope | Owner | Exit criteria |
|---|---|---|---|---|
| **1. Harden** | Months 1–2 | Telephony and speech vendors chosen; held-out test set; DMS sandbox | Digital/IT lead with Sales Ops | Held-out set: no unintended basket changes. Speech: misheard quantities or brands in under 3% of order lines on recorded shop audio. End-to-end voice delay under 1.5 seconds. Consent and DND process signed off by Legal. |
| **2. Pilot** | Months 3–4 | 1 distributor, about 2,000 outlets, Hindi and one southern language, matched control group called by people | Regional Sales Manager | All of the pilot exit criteria below |
| **3. Regional** | Months 5–8 | 5 distributors, about 50,000 outlets a day, 5 languages | Head of GT Sales, region | Pilot criteria hold at volume. Distributors accept the orders through the API without manual re-keying. |
| **4. National** | Months 9–15 | 500,000 outlets a day, all languages | Head of GT Sales with Digital/IT | Cost per order below the human baseline. 99.9% of orders delivered to the DMS within 5 minutes. |

**Pilot exit criteria** (stage 2 to stage 3):

1. **Order accuracy.** Zero orders placed without an explicit confirmation of the latest read-back. In a manual audit of 500 calls, 99.5% of order lines match what the retailer said.
2. **Conversion.** Orders per connected call are not lower than the human control group.
3. **Order value.** Average order value is not lower than the control group, and cross-sell acceptance is reported.
4. **Automation.** At least 90% of connected calls finish without a person.
5. **Retailer experience.** Opt-outs are under 2% of connected calls. Average satisfaction is at least 4 out of 5.
6. **Follow-up.** Complaints and callbacks are actioned within the agreed time: 48 hours for complaints, the requested day for callbacks.
7. **Cost.** All-in cost per order is below the control group's.

## Who owns what

| Owner | Responsibility |
|---|---|
| Head of GT Sales (business sponsor) | Pilot targets, retailer communication, go/no-go at each stage |
| Sales Operations | Call lists and schedules, escalation desk, complaint and callback follow-up |
| Digital/IT | Platform, vendor integration, security, uptime |
| Data Science | Recommendation and cross-sell rules, measuring the pilot against the control group, held-out evaluations |
| Distributor partners | DMS API access, live stock and price feeds, order acknowledgements |
| Legal and Compliance | Consent, DND registry checks, call recording notices, data protection |

## Technical work by layer

| Layer | Prototype | Production work |
|---|---|---|
| Telephony | Simulated in the browser | Indian CPaaS provider with outbound calling. Number masking. Window-aware dialler that paces calls by distributor and time slot. Second provider for failover. |
| Speech | Chrome's built-in speech services | Streaming speech-to-text and text-to-speech for Indian languages, evaluated on recorded shop audio in stage 1. Barge-in, so the retailer can interrupt the agent mid-sentence. |
| Understanding | Rules plus similarity matching, with a sarvam-105b fallback for turns the rules can't parse (on when a Sarvam key is set; `--no-model` turns it off) | Keep the rules for common patterns; the model reads turns the rules can't parse and turns that say several things at once (a shelf count, an order and a complaint), as now. Keep two providers behind one interface (sarvam-105b today, Gemini tested as a backup) and choose by held-out accuracy at the latency a call allows: in the 9 Dec comparison Gemini 2.5 Flash needed 5.5 s a call to match Sarvam’s 4/12. Grow the held-out set and re-measure on every release. The model returns a structured request (product, pack, quantity, intent); the application validates it before anything changes. |
| Recommendation | History-based score and one cross-sell rule | Learn reorder quantities and cross-sell acceptance from pilot outcomes. Add schemes and promotions with Sales approval. |
| Data | Workbook snapshot | Retailer master and purchase history from the sales data warehouse (daily). Stock and prices from the DMS (live, or every 15 minutes at least). |
| Orders | JSON record with download | API push to the DMS with acknowledgement, retry and reconciliation. Distributor rejections flow back into a follow-up task. |
| Operations | Single SQLite file | Stateless call workers. A shared database for calls, orders and tasks. A queue for scheduled calls and callbacks. Dashboards for live calls, conversion and escalations. Call recordings stored with consent. |

## Scaling to 500,000 outlets a day

**Load.** 500,000 calls of about 3 minutes each is 15 lakh call minutes a day. The workbook's calling windows put 40% of outlets in 17:00–19:00. If that holds nationally, about 200,000 calls fall in those two hours, which means about 5,000 simultaneous calls at peak against an average of about 2,800 (see B).

**Design for the peak:**

- **Spread the load.** Overdue and high-value outlets are called in their preferred window. Others are offered earlier slots, and the agent asks if a different time suits them. Reaching the average instead of the peak cuts telephony and speech capacity by about 45%.
- **Scale out, not up.** Each call is an independent session. Call workers scale horizontally across two Indian cloud regions, and session state sits in a shared store, so a lost worker loses no call.
- **Protect the database.** Orders, stock deductions and tasks are written in short transactions keyed by distributor. Stock is checked at confirmation as well as at each line, as in the prototype.
- **Degrade safely.** If the language model is unavailable, the rules still run. If speech recognition confidence is low, the agent asks again and never guesses. If the DMS is unreachable, orders queue and are retried, and the distributor sees each order exactly once.

**Coverage.** “500,000 a day” here means connected calls, the basis of the cost model in D and the load above. Attempts, retries, connections, orders and unique outlets are different numbers. The rates below are planning assumptions to be replaced with stage 1–2 pilot data.

| Measure | Per day | Per month (26 calling days) | Assumption |
|---|---|---|---|
| Connected calls | 5,00,000 | 1.3 crore | Design capacity |
| Dial attempts needed | about 8.3 lakh | about 2.2 crore | 60% of attempts connect |
| Of which retries (no answer, busy, callback) | about 2.5 lakh | about 65 lakh | 30% of attempts are retries |
| Orders | 1.5–2 lakh | 39–52 lakh | 30–40% of connected calls order |
| Unique outlets reached once per purchase cycle | n/a | about 53 lakh | 10% of connected calls are callbacks or repeats; each outlet is called 2.2 times a month, the workbook’s average order frequency |

Unanswered attempts ring for about 30 seconds and use no speech, so they add dialler and telephony capacity but little to the speech load. The peak of 5,000 simultaneous calls counts connected calls only.

## Production cost estimate

These are planning assumptions per connected minute, to be replaced by vendor quotes in stage 1. The demo costs ₹0 without a key, or about ₹3–4 per call with the optional Sarvam voice.

| Component | Low | High | Notes |
|---|---:|---:|---|
| Carrier (outbound calling) | ₹0.40 | ₹1.00 | Indian CPaaS, per connected minute |
| Speech-to-text (streaming) | ₹0.50 | ₹1.50 | Indian languages and code-mixed speech. Sarvam’s published pay-as-you-go rate is ₹0.49 per minute. |
| Text-to-speech | ₹0.30 | ₹1.00 | Neural voices per language. At Sarvam’s published ₹2–3 per 1,000 characters, an agent speaking about 400 characters a minute costs ₹0.80–1.20 a minute before volume discounts. |
| Language model hosting | ₹0.10 | ₹0.50 | Only for turns the rules can't parse, so it's a minority of turns. Self-hosted open model or hosted API. |
| Compute, storage, monitoring | ₹0.10 | ₹0.30 | Call workers, database, recordings |
| **Total per minute** | **₹1.40** | **₹4.30** | |
| Per 3-minute call | ₹4.20 | ₹12.90 | |
| Per day at 500,000 calls, with 10% for retries and a 5% escalation desk | ₹28 lakh | ₹76 lakh | Human-telecaller equivalent: about ₹97 lakh a day (see D) |

## Next steps carried over from the prototype

1. **Held-out evaluation set.** Collect 200 or more conversations written by people who haven't seen the rules, spread across languages and the six surprise scenarios. Label each turn with intent, SKU, pack, quantity and the expected basket change. Report completed orders, lost requests and unintended basket changes. Re-run on every release.
2. **Model evaluation against that set.** Done once for the prototype: On a held-out set of 12 retailer conversations written by someone else and never read during development, rules alone end 2 of 12 cases in exactly the expected state (orders, lines, total and follow-up tasks); rules plus the model end 4 of 12. Follow-up tasks are right in 12 of 12 instead of 9. Neither places a wrong order. Model calls took 0.36 s on average (0.48 s at most). A model-first variant (the model plans most turns, the application validates) did not beat the fallback on that set and added about 0.5 s a turn; it stays behind a switch. Next: re-run on the larger set with a cue-following runner, compare both modes on fresh spoken calls, try a self-hosted open model against the hosted one, and measure end-to-end delay on real calls.
3. **Live microphone rehearsal.** Record shop-noise calls in Hindi and English, and log transcript errors separately from interpretation errors.
4. **Small conversation items:**
   - Turn callback wording ("kal shaam", "next Monday") into a scheduled slot.
   - Learn pack-per-box conversions from distributor data, so "10 boxes" can be quoted in packs.
   - Narrow "chhota wala" to the product being discussed, not every small pack.

## Compliance

- **Consent and DND.** Calls go only to retailers who have consented to order calls from their distributor or Marico, checked against the national DND registry under TRAI's commercial communication rules.
- **Disclosure.** The agent introduces itself as an automated assistant, and the retailer can ask for a person at any time.
- **Data protection.** Retailer contact and purchase data are processed under the Digital Personal Data Protection Act, 2023, stored in India and kept only as long as needed.
- **Recordings.** The retailer is told at the start of the call that it is recorded.
- **No real calls until approved.** As the brief requires, any live calling waits for an approved, consent-based setup. The prototype uses synthetic contact IDs only.
