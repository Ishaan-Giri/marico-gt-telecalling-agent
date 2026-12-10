# Project plan — AI-Powered General Trade Telecalling

Build a simulated outbound sales agent that can verify a retailer, discuss replenishment in the retailer’s preferred language, and hand a confirmed, stock-valid order to a distributor. All contacts and commercial records come from the supplied synthetic workbook.

## Current build and intended design

The demo runs without an API key. The dialogue engine matches phrases and ranks similar utterances with TF-IDF. Python resolves catalogue entries, checks the assigned distributor’s stock and billing price, holds the basket, reads back the order, and writes confirmed orders to SQLite. The browser supports speech input and playback. A separate optional local recognizer accepts English speech.

The next implementation needs to handle several intentions in one turn, keep an unanswered question through interruptions, and distinguish acceptance of an offer from confirmation of a read-back. English, Hindi and Hinglish are the first three varieties under test. Keep the application responsible for all basket edits and order commitment. Evaluate a free-tier language model only if held-out conversations show enough improvement to justify an online dependency. The demo must still work without a key.

## Executable baseline · 8 December 2026 (updated end of day)

Run from the project root with Python. Each test starts with a fresh temporary SQLite database and imports the supplied workbook. The suite exercises the same conversation engine as the browser. No microphone or network is required.

```bash
python -B -m unittest discover -s tests -v
```

Results after the 8 December conversation fixes and the surprise-scenario rehearsal (the morning baseline was 31 of 57):

| Suite | Passed | Failed | What the result covers |
|---|---:|---:|---|
| [Workbook cases CS01–CS19](tests/test_workbook.py) | 19 | 0 | One scripted interaction per supplied row, including stock refusal, corrected read-back, human handoff and durable opt-out. |
| [Interruption cases I1–I10](tests/test_interruptions.py), English | 10 | 0 | Was 4 of 10. |
| Same cases, Devanagari Hindi | 10 | 0 | Was 3 of 10. |
| Same cases, Hinglish | 10 | 0 | Was 1 of 10. |
| [Demo replays](tests/test_demo.py) | 15 | 0 | Hindi six-pack order, the brief’s dialogue (two versions), relevant small-bottle clarification, price question that survives a pack clarification, Hindi kept through one English question, mid-order callback that records the draft, discount request logged without losing the open quantity, complaint during a cross-sell, accepting an offer by brand name, “Yes, confirm”, price question during a cross-sell, negated-number corrections in three languages, “who are you?” answered, and a quantity kept through a which-pack question. |
| [Order controls](tests/test_demo.py) | 3 | 0 | Verified the calling window and suppression, idempotent confirmation, and two concurrent calls competing for the last available stock. |
| [Trade-up](tests/test_demo.py) | 1 | 0 | Accepting the 200 ml to 500 ml trade-up keeps at least the ordered volume. |
| [Review regressions](tests/test_review_regressions.py) | 63 | 0 | Added 8 Dec night: wordings from the project review, the live voice sessions and the independent reviews of 84d58ae and 14bac72 (see below). |
| [Language-model fallback](tests/test_review_regressions.py) | 7 | 0 | With a stand-in model: asked only when the rules give up and never for low-confidence speech, its reading validated by the rules (stock included), a yes it reads never places an order, follow-ups keep the retailer’s words. |
| [Model-first and explicit confirmation](tests/test_review_regressions.py) | 14 | 0 | Model-first with a stand-in planner (9: multi-action turns, unsupported packs and unsaid quantities asked, stock still checked, explicit confirmation and opt-outs bypass the model); confirmations with more words (5). |
| **Total** | **181** | **0** | **188 independently runnable text scenarios** (plus 32 speech, streaming, key-loading and model-provider tests: 220 overall). Every turn of every scenario also checks that “updated” is said only when the basket changed. |

These scripts were visible while the fixes were made, so they show the agent meets its stated behaviour, not how it handles wordings nobody has tried. The held-out evaluation that would measure that is deferred to the roadmap.

Later the same day: complaints now name the outlet’s last order on record (reply and task), discount requests are logged and return to the open question, a complaint or language switch during a cross-sell repeats the offer, offers can be accepted by brand (“haan, saffola 3 pack”), “Yes, confirm” is accepted, and “10 nahi, 12 kar do” / “Not 10, make it 12” corrects the line. These were found by rehearsing the six surprise scenarios against the engine.

What changed earlier: “confirm” during an offer no longer adds the offered item. Callback requests in English, Hindi and Hinglish (“agle hafte phone karna”) are recognised and keep any draft basket in the follow-up task. A complaint is logged and the order continues. Price questions and language switches no longer replace an open quantity question. Order lines and a price question in one turn are both handled. Hindi stays the call language unless the retailer asks to switch or speaks two English sentences in a row. Romanised Hindi numbers, “do” (two) versus “kar do” (do it), and size words (“small bottle”, “bada pack”) are understood.

Failures are ordinary assertions. A failing run exits with a nonzero status and names the conversation and turn where the expectation first broke. To replay one failure:

```bash
python -B -m unittest -v tests.test_interruptions.Hinglish.test_I05_decline_and_request_callback
```

R002 is the common fixture so language comparisons use the same purchase history, inventory and prices. R001, the outlet associated with the brief’s illustrative name, is on the do-not-call list. The suite checks that restriction and uses R002 to exercise the sample order. Passing a workbook case establishes its particular acceptance criterion. For example, CS06 verifies that a complaint is logged, while I6 asks whether the retailer can continue the interrupted order.

## Primary acceptance test: interruption without loss

A retailer can interrupt, correct, decline or ask a follow-up at any point without losing the original request or changing the order unintentionally.

The agent must follow these rules:

1. **Only explicit edits change the basket.** A change needs an add, set or remove request with a resolved SKU and a whole-pack quantity. Questions, complaints, language switches and declined offers never alter the basket.
2. **Unfinished requests persist.** If the agent is waiting for a quantity or pack choice and the retailer asks something else, the agent answers and then returns to the open item.
3. **Confirmation binds to a read-back.** Confirmation counts only for the basket version that was last read back. Any later change voids it and triggers a fresh read-back.
4. **Accepting an offer needs acceptance of that offer.** “Confirm” said during a cross-sell does not add the offered item.
5. **Outcomes can combine.** A decline with a callback request records both. A complaint raised during an order is logged, and the order can continue.
6. **Every basket change is traceable.** Each change links to the retailer turn that caused it and is spoken back to the retailer.

The tests check for a premature persisted order after each non-final turn. Individual scenarios check draft contents, follow-up tasks, or whether the next retailer reply resolves the right pending request. Confirmed-order checks compare the recorded lines, billing values and stock movements with the workbook.

| # | Retailer behaviour | Must hold |
|---|---|---|
| I1 | While the agent waits for a quantity, the retailer asks the price of another product | The price comes from the catalogue. The agent returns to the quantity question. The basket is unchanged. |
| I2 | Gives two order lines and a question in one sentence | Both lines are staged and the question is answered. Nothing is dropped. |
| I3 | Corrects one line at read-back (“make the 500 ml 15”) | Only that line changes. A fresh read-back follows, and the earlier confirmation is void. |
| I4 | Says “confirm” while a cross-sell is on offer | The offered item is not added. The agent clarifies or moves to read-back. |
| I5 | Declines today but asks for a call next week | No order is created. A callback task records the requested time. |
| I6 | Complains about the previous order mid-call | Record the retailer’s description of the earlier delivery, preserve the basket, and let the retailer continue. Link a prior order ID only when it can be verified. |
| I7 | Switches from Hindi to English mid-order | The basket and the open request carry over. |
| I8 | Asks for an out-of-stock product or more than available stock, then accepts the alternative | Only the accepted, stock-valid line enters the basket. |
| I9 | Gives unclear or low-confidence speech during a correction | No change is applied. The agent asks again. |
| I10 | Asks to remove a line, then changes their mind | The final basket matches the last explicit instruction. |

The target is zero unintended basket changes and zero lost open requests across these ten cases in all three language varieties. The six surprise tests map to I7 (language switch), CS03/I8 (stockout), CS06/I6 (complaint), CS04/I3 (correction), CS07 (boxes) and I5 (decline plus callback).

## Schedule to the deadline (end of day, 10 December 2026; moved from 9 December)

Agreed on 8 December. The free-tier model evaluation and the held-out conversation set are dropped for this submission and move to the roadmap (E) as next steps. Deliverables B–E are written as Markdown in `docs/`, plus one combined PDF that the console’s “Project brief” link opens.

| When | Work | Done |
|---|---|---|
| 8 Dec | Put the project under git (local only). | Done |
| 8 Dec | Fix conversation failures in order: I4, I5, I1/I7, then I2/I6 and the remaining Hindi and Hinglish gaps. Rerun the full suite after each fix and update the baseline table. | Done: 59 of 59 |
| 8 Dec | Write B (architecture) and C (business logic). | Done: [B](docs/B_architecture.md), [C](docs/C_business_logic.md). Also fixed a trade-up bug found while documenting C (10 × 200 ml became 1 × 500 ml); 60 of 60 tests pass. |
| 9 Dec morning | Live microphone check in Chrome, one Hindi and one English call (needs the user at the machine). Fix what breaks. | First user test on 8 Dec evening: five calls ended with no retailer turn because Start call did not begin listening, “app kon h?” was not answered, and “Make it 15” lost its quantity at the which-pack question. All three fixed; Start call now greets, then listens, and microphone errors are explained. Repeat the live check. Done without a microphone on 8 Dec: a full Hindi call driven through the browser UI in headless Chrome (no script errors, order download link works), the full HTTP API path, and server voice playback. |
| 9 Dec | Write D (business impact) and E (roadmap and scale to 500,000 outlets a day). | Done early (8 Dec): [D](docs/D_business_impact.md), [E](docs/E_roadmap.md). |
| 9 Dec | README, demo script, combined PDF, final test run and plan update. | Done early (8 Dec): [README](README.md), [demo run sheet](docs/demo_script.md), [business-case.pdf](docs/business-case.pdf) (rebuild with `python3 docs/build_pdf.py`), 68 of 68 tests. Rerun after the microphone check. |

**8 December evening: paid services allowed.** The user lifted the no-paid-services rule. Sarvam AI speech is added as an optional, key-gated path:

- **Listening.** Saaras v4 speech-to-text, with language auto-detection and Marico brands as key terms, using hands-free pause detection.
- **Speaking.** Bulbul v3 voices.
- **Without a key.** The app runs as before.
- **Key handling.** The key is read from `SARVAM_API_KEY` only and never stored or sent to the browser.
- **Tests.** 9 new tests check the client and server routes against a local stand-in for the API. The total is 77 of 77.
- **Next.** A live Sarvam call by the user, with their own key, is the next check. The rule engine still decides every basket change. A language model for unparsed turns remains a roadmap item until it can be evaluated.

**8 December night: project review.** The user's Chrome cannot reach Chrome's online speech service (error "network"), so Browser voice does not work on the demo machine. Live voice therefore depends on Sarvam voice with the user's own `SARVAM_API_KEY`. Local English works offline but is English only.

The review drove the engine with retailer wordings that no test uses. The 77 saved tests still pass. Results:

- **Wrong or misleading result, no question asked:**
  - “10 dabbe” / “2 peti” became 10 or 2 pieces. Only English “boxes/cartons” triggers the pack-count question.
  - “Actually make it 20 not 15” kept 15 but said the basket was updated. The Hindi-order rule “10 nahi 12 → 12” was applied to English word order.
  - An English complaint that names products (“you sent Saffola Active instead of Gold”) was read as order lines.
- **Not understood:**
  - “haan, 10 litre bhej dena” for the 1-litre offer (from the brief's own sample dialogue).
  - “send the same as last time”, “fine, go ahead” and “kya naya aaya hai”.
  - A Hindi complaint with no complaint keyword (“2 packet phate hue the”).
- **Ended too early:** “nahi, abhi kuch nahi chahiye” ends the call at once, so a retailer who refuses and then agrees to a callback on the next turn never gets the chance. The surprise scenario expects exactly this. Only refusal plus callback in one sentence works today.
- **Wording:** a stocked-out product is reported as “0 packs available”.

**Step 2 done (8 December night).** All the wrong-result and early-ending cases above are fixed, each with a regression test in [test_review_regressions.py](tests/test_review_regressions.py):

- **Boxes.** “Dabbe/peti/cartons” ask for the pack count. A box count is never carried into a pack quantity.
- **Negated numbers.** In English the wanted number comes first (“20, not 15”, “20 instead of 15”). In Hindi it comes last (“15 ki jagah 20”, “10 nahi, 12”).
- **“Updated”.** It is said only when the basket changed. A shared check in the test harness enforces this on every turn of every test.
- **Complaints.** Described complaints are logged: damaged, short or wrong goods next to a delivery word, or “ordered X, got Y”. “No, wrong one, I meant 200 ml” stays an in-call correction.
- **Refusals.** An ordinary refusal, including at the greeting, gets one callback offer. A yes or a time records the callback. A second refusal ends the call with no task. An opt-out still ends at once. Starting an order instead carries on.
- **Volumes.** “10 litre” resolves the product first (the named or offered one). It is converted only when the volume divides the pack exactly, and the conversion is said aloud, including before a stock limit.
- **“Same as last time”.** The agent names the SKU and its last quantity, or the outlet's last order, and asks before adding.
- **Smaller fixes.** Stocked-out products are said plainly. A bare “haan” to a quantity question repeats the question. Plain English sentences count towards the English switch; romanised Hindi keeps Hindi.

The demo run sheet's sections were replayed through the engine afterwards, and B–E, the README and the run sheet were updated. Still not understood: open questions such as “kya naya aaya hai”. Those are left to the language-model trial.

The held-out set is being kept from the developer: `retailer-holdout-v1.json` is git-ignored and must not be read until the language-model trial is ready to be scored.

**Remaining for 9 December:**

1. Live Sarvam voice check by the user. **Passed (8 Dec, 19:48):**
   - A full Hindi voice call to R024 (Balaji Mart) placed order GT-03B3AE74E990 (₹1,632). Sarvam transcribed every turn, including numbers.
   - A request above stock (18 asked, 17 available) was refused, then corrected to 17. The cross-sell was declined and the read-back confirmed.
   - **Gap found:** on a Telugu outlet (R033) the retailer spoke Hindi and the agent stayed in Telugu. Today only a named language or two English sentences switch the call; the language Sarvam detects is not used.
   - **Second live session (8 Dec evening).** The English switch worked. Three problems were found and fixed the same evening:
     - **Silent replies.** The browser's length-based end-of-speech guess fired while Sarvam was still generating the voice. It started listening, and listening cancels playback. Network audio now ends only when it really ends.
     - **Voice delay.** Sarvam's ordinary request takes about as long as the speech (measured 6.9–17 s). The voice is now streamed over a kept-open websocket: first audio arrives in 0.4–1.3 s after a request, and in the browser the greeting's voice started 0.8 s after Start call.
       - A stale connection is retried once on a fresh one. If streaming fails, the whole-reply request and then eSpeak are used.
       - Verified with real Sarvam, including after 45 s idle, and in headless Chrome.
     - **Missed Hindi.** “जी चाहिए” was not taken as a yes. Sarvam writes Hindi in Devanagari, so the surprise scenarios were replayed in Devanagari, and the missing forms were added: चाहिए/भेज दो as yes, कन्फर्म, इंसान से बात, रेट, बिज़ी, कॉल कर लेना and “आपका नाम” (answered with the intro).
     - The listener's noise floor no longer starts from a loud first frame.
     - Tests: 116 (8 for streaming against a local websocket stand-in, 7 for Devanagari).
   - **Third live session (8 Dec, about 20:15).** Twice a retailer turn appeared that the user had not said: “Parachute.” and “नमस्ते, मैं।”.
     - **Cause, confirmed by test:** with brand names sent as key terms, Sarvam transcribed 1.5 s of pure silence as “Set Wet.”; without them it returned nothing.
     - **Fixes:** a transcript that is only brand names is checked again without key terms and dropped if empty (verified live: silence now returns nothing). The listener needs about 0.25 s of sustained sound to start a turn, sets its noise floor from the quietest of its first frames, and opens the microphone 0.4 s after the agent stops speaking.
     - **Conversation fixes from the same call:**
       - “नहीं चाहिए” to one suggested product declines that product, not the whole call.
       - “और क्या-क्या है?” lists the outlet's usual in-stock products.
       - “फोन काट दीजिए” ends the call.
       - “कल बात करते हैं” is a callback.
     - Tests: 122.
   - **Independent review of 84d58ae (8 Dec night).** Four findings, all reproduced, then fixed with tests:
     - **High:** after a read-back, a low-confidence “make that three” got “please repeat”, and a following “Yes” placed the original six-pack order. An unclear turn now voids the read-back; a later yes gets a fresh read-back.
     - **High:** “Not 7” set the line to 7. A rejected number with no replacement now changes nothing and asks for the quantity. “Nahi, 8 kar do” still corrects.
     - **High:** “Cancel the entire order” and “No order today” kept the draft. Whole-order cancellation is now its own intent: it clears the draft, says so and offers one callback. “That is all” still finishes the order.
     - **Medium:** Local English transcription was sent to Sarvam whenever a key was set, failing with “Call not found”. The local microphone now asks for the local engine.
   - **Fourth live session (R027).** Callback requests with a delay or a time were missed: “5 मिनट बाद कॉल करें”, “1 घंटे बाद कॉल करिए”, “9:30 बजे कॉल करिए”, and “9:45” in reply to the callback offer. All are now callbacks. Tests: 132.
   - **Independent review of 14bac72 (8 Dec night).** Four findings, all reproduced, then fixed with tests. The common cause: the agent acted on a word (“call”, “cancel”, “yes”, “7”) before resolving what the retailer was refusing.
     - **High:** “Don’t call me.” created a callback task, and “I might be free tomorrow, please do not book a callback yet” booked one. “Don’t call me” is now an opt-out like “do not call me”; a refused callback (“do not book a callback”, “no callback please”, “callback mat karo”) books nothing. “Don’t call me now, call me tomorrow” is a callback, not a permanent opt-out.
     - **High:** “Is Livon 50 ml in stock? Yes” during a Parachute read-back quoted Livon and placed the order on the trailing yes. A yes said in the same breath as a question can no longer place an order: the agent answers, then reads the order back again.
     - **High:** “Not 7 packs” set the line to 7. A leading “not” now rejects the number; “7 nahi chahiye”, “7 नहीं” and “I don’t want 7” also ask for the quantity. Found while testing: “7 nahi chahiye” had loosely matched “order nahi chahiye” and cancelled the whole order, so a rejected number is now checked before any intent.
     - **Medium:** “Cancel the entire order and call me tomorrow” kept the cancelled six packs in the callback task; cancel is now checked before callback and the task carries no draft. “Don’t cancel the order” emptied the draft; it now keeps it and reads it back.
     - Tests: 140.
   - **Step 3: language-model trial (8 Dec night).** Sarvam’s sarvam-m and sarvam-30b are deprecated; sarvam-105b works. With reasoning on it took 3–7 s and sometimes spent all its tokens thinking; with reasoning off, about 0.4 s. Design: the model is asked only when the rules give up on a wording (never for low-confidence audio), outside the database lock. It names one action from a fixed list; that action becomes a plain phrase the rules understand and validate. It can never place an order. The design was frozen before the held-out set was run.
     - **Held-out result** (`tools/evaluate_holdout.py`, which prints counts only; the developer has not read the file): On a held-out set of 12 retailer conversations written by someone else and never read during development, rules alone end 2 of 12 cases in exactly the expected state (orders, lines, total and follow-up tasks); rules plus the model end 4 of 12. Follow-up tasks are right in 12 of 12 instead of 9. Neither places a wrong order. Model calls took 0.36 s on average (0.48 s at most).
     - Per-case diagnostics were not run, to keep the set blind, so the reason most held-out calls end without the expected order is not known. Likely candidates, unverified: the scripts have 3–4 retailer lines while this agent asks more questions (history suggestion, cross-sell, read-back) before an order, and a confirmation read by the model deliberately earns a read-back instead of an order. Whoever wrote the set can check this by reading the transcripts.
     - Decision: by the agreed rule (keep the model only if it beats the rules on the held-out set without wrong orders), the fallback stays on whenever a Sarvam key is set. `--no-model` turns it off. Tests: 147.
   - **Evaluation corrected, then model-first trialled (8 Dec, late night; from an external review).**
     - The fixed-script results above are kept as the baseline and re-run unchanged (2/12 and 4/12).
     - The scorer now reports where unfinished calls stopped (aggregate counts only). Fixed script, rules only: 6 at an optional offer, 3 at the identity check. This supports the extra-turn hypothesis: the scripts' 3–4 lines run out while the agent is still on its own questions.
     - A cue-following runner (`--follow-cues`): a blind evaluator (the model, acting only as the runner) reads each line's cue and the agent's last reply, and may first give one neutral reply, “yes” to the identity check or “no” to an optional offer. It never confirms an order. With it, about two replies per call were inserted, and the order score did not move (4/12 in every mode). The bottleneck moved: 6–7 calls then end with the agent asking which pack.
     - Model-first understanding, behind `--understanding model-first`. The model plans most turns: several actions (shelf-stock observation, order lines, questions, callbacks…) or one clarification. It gets the retailer’s words, the open question, the basket, the catalogue and the outlet’s purchase history. The application keeps control: plain yes/no/confirm, bare numbers, opt-outs and unclear audio never reach the model. A product must be supported by the retailer’s words, the open question, the basket or a unique history match, otherwise the agent asks which pack. A quantity must have been said (volumes count). Stock, billing and order placement are unchanged. 9 stand-in tests.
     - Held-out result: model-first did not beat the fallback. Fully correct: 4/12 and 2/12 across two cue-following runs (fallback 4/12 and 3/12; one or two cases are run-to-run noise on 12). Orders right: 4/12 everywhere. No wrong orders in any mode. With model-first, more calls reach the read-back: of the 3 that ended awaiting confirmation, 2 had a confirmation the model read and the application held for an explicit yes (by design).
     - Delay before speech (agent time per turn): rules 20–45 ms; fallback 0.2–0.5 s mean; model-first 0.6–1.1 s mean. Sarvam spikes of 5–10 s were seen, so every model call now has one 3-second deadline, after which the rules answer alone.
     - Experiments on the held-out set stopped here to avoid fitting it. Demo default stays the fallback; model-first stays behind the switch until fresh spoken calls compare the two.
   - **Decision (8 Dec, user): a confirmation with more words places the order.** Checked against the brief and workbook: both require *explicit* confirmation after a read-back (brief: “Seek explicit confirmation before finalising the order”; workbook README: “obtain explicit retailer confirmation before creating an order”), not a single word, and the brief’s own sample confirms with “Haan, confirm kar dijiye”. CS17 (only the corrected order is finalised) and CS18 (no guessed order) set the limits. The rule, decided by the application, not the model: directly after the latest read-back, a turn that contains a yes or confirm phrase (or “order” with a go-ahead verb such as “laga do”, “place”) and nothing that changes, questions or delays the order (no number, product, negation, “wait”, “but”, question or time) places the order. Unclear audio and confirmations read only by the model still earn a fresh read-back. The order record keeps the retailer’s exact words (`confirmation_text`). The held-out set was not re-run for this change. Tests: 161.
   - **Fix (9 Dec review): a deferred decision placed the order.** After a ₹1,056 read-back, “I will confirm once the owner approves”, “Okay, let me check with my partner first” and “Yes, I have a complaint” each placed the order: the 8 Dec check looked for a yes or confirm word and a short list of blocking words, and ran before complaint handling. The check is now an allowlist: every word must be approval vocabulary (yes, confirm, “sahi hai”, “laga do”, “order”, politeness words), so any other word keeps the draft open. A deferral (“owner”, “partner”, “malik se poochta hoon”, “ruko”, “ek minute”, “let me check”) gets a new reply in all 11 languages: the order is not placed yet, the agent will wait or call back. A later yes earns a fresh read-back first; a deferral with a time (“malik se puchh ke kal batata hoon”) books a callback whose note carries the unplaced draft. “Yes, I have a complaint” logs the complaint and reads the order back. Model-first leaves deferrals to the rules.
   - **Fix (9 Dec review): a model-first product that contradicts the retailer’s words.** A stand-in planner proposing Saffola Peanut Butter for “two bottles of Livon 50 ml” was accepted (the product has one pack, which passed the pack check). A product the retailer names now outranks the planner: an action whose product does not best match the named words is dropped and the rules handle the turn. This tests the validator, not how often the live model errs. Model-first stays behind its switch.
   - **Fixes from live calls 46–47 (9 Dec, 00:38).** “हाँ, कर दो” to a suggestion was not understood by the rules (call 47 only worked because the model caught it): “kar do / कर दो / laga do” now count as yes. “कोकोनट ऑयल” and other Hindi product words (सीरम, हनी, पीनट बटर, क्रीम, जेल…) now map to catalogue terms. With two lines in the basket, an unparsed turn at the read-back asked “which pack?” across the basket; it now asks to repeat. “मेरा ऑर्डर क्या था?” / “what’s my order” reads the draft back (a regex, not the phrase index, because new index phrases shifted TF-IDF and turned “नहीं चाहिए” into a cancel; caught by an existing test). Tests: 171.
   - **Spoken read-back (9 Dec, user).** “500 ml × 20” was spoken as “500 ml times 20” and ran straight into its price. Each order line is now a sentence in the call’s language: “20 packs of Parachute Coconut Oil 500 ml for ₹3,520.” / “Parachute Coconut Oil 500 ml के 20 पैक, कीमत ₹3,520।”, with templates in all 11 languages (a comma between pack size and count where the count follows the size, so two numbers never run together). One line is read without a separate price, since the total is its price. The complaint reply reads the last order the same way. Staff notes keep the compact “× 6”. Tests: 174.
   - **Fixes from the second 9 Dec audit (all reproduced first, then fixed; tests: 183).**
     1. *Questions about confirming placed the order:* “Can you confirm”, “Can I confirm”, “Confirm?” (with or without the “?”). A turn that opens as a question (can/could/shall/kya…) or carries “?” and contains only confirmation words now gets a fresh read-back. “can”, “you” and “i” left the approval vocabulary.
     2. *Identity:* “Yes, I can hear you, but this is not Modern Kirana Store” verified the listener and disclosed history. A denial of the shop (negation with the shop’s name, “not the shop/owner”, “dusra/galat”) now outranks any yes and ends as wrong contact with nothing disclosed.
     3. *Shelf counts:* “I only have 4 packs of Parachute 500 ml left” set the order to 4; it is now recorded as shelf stock, said back, and the agent asks how many to send. “4 bache hain, 10 bhej do” records 4 and orders 10. “Not 7 packs of Parachute 500 ml” set 7; a rejected number followed by a product now changes nothing and asks.
     4. *Stock before suggesting:* “same as last time” offered R004 12 Saffola Active with 6 in stock; it now offers at most what is in stock, and multi-line repeats are capped line by line. The R022 trade-up replaced 7 L with 5.5 L; a trade-up is now offered only when stock covers at least the same volume.
     5. *Fallback validation:* a stand-in model proposing 3 × P020 for “Can you sort out something for my shelves” was added by the default fallback. The fallback now goes through the same check as model-first: the product must be named, open in the conversation, or (for words the rules do not know, such as “nariyal tel”) backed by the pack size and quantity the retailer said; otherwise the rules answer. The single-pack-product loophole in that check is closed.
     6. *Languages:* Assamese, Malayalam and Odia product requests that left the basket empty now work: spelling variants (পেৰাচুট, പാരച്ചൂട്ട്, ପାରାଚୁଟ…), counters after numbers (“3টা”, “৩ଟି”), number words with counters, and zero-width joiners. Rehearsal list, not an accuracy estimate.
     7. *D and E:* D no longer says cross-sell pays for the calls: ₹1.81 lakh is billing, and covering ₹5,600–₹15,200 needs 3.1%–8.4% incremental contribution margin, to be measured against a control group. E’s coverage now separates connected calls, attempts, retries, orders and unique outlets (about 53 lakh a month).
   - **Decision (9 Dec): stop growing phrase lists; finish at a spoken-call gate.** Every failed sentence turned into a new phrase rule is a list that never ends. From here, fixes are structural (how the agent uses the open question, the basket and the read-back) or safety fixes. The finish line is [docs/demo_gate.md](docs/demo_gate.md): 12 fresh spoken calls on the demo laptop, two per surprise scenario, in the caller's own words; pass at 10 of 12 with no order placed without clear approval and no outlet details told to a wrong contact; then freeze. `tools/score_gate.py` scores the calls from the database (outcome, tasks, whether the scenario happened, both safety checks on every call, agent time per turn). Checked on simulated calls and on planted unsafe calls, which it flags.
   - **Structural fixes from live call 8dd5bd6a (R019, 9 Dec 01:06; the server was still on the pre-audit build).** Replayed without the model, three turns in a row the rules could not read handed a ₹10,260 order to a person. (1) A reply that leans to yes in the retailer's own words (“हाँ कर दो, जल्दी भेजना”, “मेरा ऑर्डर कन्फर्म कर दो”, “Can you confirm?”) now gets one short question, “क्या मैं यह ऑर्डर अभी पक्का कर दूँ? हाँ या ना कहिए।” (11 languages), instead of a repeat or a re-read; away from the read-back it gets the read-back. (2) Answering “which pack?” with a size alone (“50”, “50 लीटर”, “50 के 10”) picks that pack. (3) Words that fit exactly one offered option pick it even with a misheard brand (“So Parachute Gold, 1 litre” to Gold 1 L / Active 1 L). (4) Naming a product with one pack in the basket edits that line. (5) An order given at the identity check is taken after verifying. Also: “कर दो,” before a comma was read as the number 2; and, found by the gate scorer on simulated calls, **“yes place the order” was read as “cancel the order”** by word similarity (true since before today): a cancellation now needs a cancelling or refusing word. “galat”/“dusra” count as a shop denial only with number/shop/person (“galat maal aaya” is a complaint). Tests: 190.
   - **Checked against the brief (.docx) and workbook (.xlsx).** Every capability in the brief’s table and every Call_Scenarios row (CS01–CS19) has a passing test; B–E answer each deliverable heading. The brief’s sample dialogue runs on R002 (R001 is do-not-call); its “10 litre Saffola” turn becomes 10 one-litre packs, as the workbook’s unit rule says, and is refused above stock. The one brief item still open is the language model, which is the time-boxed step 3.
   - **Demo gate rehearsed by typing (9 Dec), two runs, 12 of 12 each, no safety failure.** Claude played the retailer in typed Hindi/English on a separate gate server (port 8788, fresh `.runtime/gate.sqlite3`, rules plus Sarvam fallback), replying to what the agent actually said. This is not the spoken gate: no speech recognition, and the caller was not independent. Run 1 found five problems; all are fixed and tested (7 tests, 197 overall):
     1. *Lines lost when one item needs a question.* "Livon ke 2 carton aur Set Wet ke 10" dropped Set Wet while the boxes were asked about; "livon 13, aur saffola gold 1 litre ke 5" with 1 Saffola in stock dropped Livon. Now the lines already understood join the basket and the rest of the sentence waits until the question is answered (structural: `hold()` in the parts loop, `queued` in `after_edit`). A reply naming the brand of the pack just discussed ("chalo saffola 1 hi de do") means that pack.
     2. *Declining the offer and ordering something else in one turn* ("No, not Saffola. … Add 5 packs of the aloe vera one also.") fell to the model, whose reading dropped the new line. Leading clauses that only refuse the offered product are now set aside and the rest is the order; "the aloe vera **one**" is no longer the number 1; a language switch in the same turn as an order ("Let's talk in English. Give me 5 of those, not 9.") keeps the order; "5 packs, not 9" means 5.
     3. *Complaint without the word*: "seal khula tha, customer wapas de gaye" now counts (sealed/returned/dented/expiry added to the defect pattern).
     4. *Refusal*: "abhi order nahi dena" now declines and offers a callback. A bare "नहीं चाहिए" to a suggestion declines that product whatever the similarity match says.
     5. *Identity (from the review note)*: denials that offered a callback instead of ending the call now end it as wrong contact: the shop name in Devanagari ("यह मॉडर्न किराना नहीं है", compared by consonants, exact match for short names like "Om") and "No, this is Sharma Medical". A negation must be in the same clause as the name, so "haan Mahalaxmi Mart, maal nahi aaya" is not a denial (it was before). No denial phrasing tried disclosed history.
     - *Run 2 (new wordings, fixed code)*: 7 of 12 calls went cleanly; 5 needed a rephrase, none failed. Known and left alone (no more phrase rules): "tel rees raha tha, poora carton chipchipa" read as an order in boxes (the rephrase logged the complaint); "nahi chhota hi theek hai" to a bigger-pack offer asked how many of the bigger pack; "parachute bhi 15 kar do" asked which of six Parachute packs; "set wet deo" not recognised as deodorant; "na bhai aaj nahi, mood nahi hai" asked what is low before the second refusal worked; the boxes question does not name the product it is asking about.
   - **Decision (9 Dec): keep the fallback mode for the demo; model-first stays an experiment.** Evidence: on the held-out set the fallback took fully correct calls from 2/12 to 4/12; model-first showed no consistent gain; both typed gate runs passed 12/12 with the fallback. The rule for comparing model-first (only on calls where a misunderstanding stopped the call completing) was not triggered: every call completed.
   - **Decision (9 Dec): compound turns go to the model whole, in the default mode.** “Chaar bottle bachi hain, chhe aur bhej do, aur pichhli baar Gold ki jagah Active aaya tha” is a shelf count, an order and a complaint. The rules logged the complaint and the shelf count but lost the 6, confidently, so the fallback was never asked. Now a turn whose clauses carry two or more kinds (shelf count, order, complaint, question) is sent to the multi-action reader (`model.plan`, the same one model-first uses) with the last lines, the basket and the open question. The application still verifies identity first (no reading before it), checks each action against the retailer's words, stock and prices, and places nothing without a read-back and a yes. New evidence rules, found by running sarvam-105b on the sentence: a product named only in a complaint clause is not evidence for an order; with no product in the words, only the product the agent just asked about (or, with no open question, the basket's only line) may take the number, and shelf counts are held to the same rule; otherwise the agent keeps the number and asks “6 पैक किस सामान के भेजूँ?” (new prompt in 11 languages) and the next answer takes the 6. Live model, four situations: after a suggestion, the 4 and the 6 go to the suggested pack; nothing open, or the model putting them on another basket line, asks which product; a named product is taken. Held-out set: 4/12 fully correct, the same cases as the fallback alone, no wrong orders, 21 model calls at 0.35 s mean (model-first: 4/12, 39 calls). 8 tests (205 overall).
   - **Decision (9 Dec): Gemini added as an optional model provider; Sarvam stays the default.** `TRADECALL_LLM=sarvam|gemini` (or `app.py --llm`), `GEMINI_API_KEY`, `GEMINI_MODEL` (default gemini-2.5-flash), `GEMINI_REASONING` (default none). Both go through the same OpenAI-style chat API, prompts and validation; speech stays with Sarvam. Held-out set, default mode, no wrong orders in any run: sarvam-105b 4/12, 0.60 s mean; gemini-2.5-flash 2/12 within the live 3 s budget (1.81 s mean, many calls cut off) and 4/12, the same cases, only with a 10 s budget (5.53 s mean); gemini-2.5-flash-lite 2/12 (no gain over rules), 0.31 s; gemini-3.8-flash timed out on 2 of 3 probe calls. Latency measured on a free-tier key. `evaluate_holdout.py --default-only` runs one mode to save calls; `TRADECALL_MODEL_TIMEOUT` changes the budget for experiments only.
   - **Fix found by the comparison: a size is not a quantity.** Sarvam, as the fallback, read “saffola gold 1 litre 5 bhej do” as 5 of the 5-litre pack and 1 of the 1-litre pack; the check let it through because any number in the sentence counted as both size and quantity. Now numbers said as sizes (“1 litre”) are not quantities, a pack whose size contradicts the size said for that product is refused, and a total volume (“10 litre” of the 1-litre pack) is the quantity only when no count was said. Gemini 2.5 Flash had read it right. 9 new tests (8 provider, 1 regression; 214 overall).
   - **Still to run by voice:** a quantity correction on R002 (“make it 20, not 15” / “15 ki jagah 20”), and a Hindi-to-English switch followed by a refusal and a callback.
2. ~~Fix the wrong-result and early-ending cases in the rules.~~ Done; see above.
3. Optionally, a key-gated language-model understanding layer that proposes structured actions, which the rule engine validates. It would be measured on a held-out set of unscripted turns written before tuning.
4. Update B–E, rebuild the PDF, rehearse all six surprise scenarios by voice, and record a backup demo video.

## Plan for 10 December (final day)

**Fixed first (10 Dec, reported by the reviewer on the current build): wrong-shop disclosure.** “Yes, I work next door. You’ve reached the shop opposite Modern Kirana Store.” was verified because the turn opened with yes, and the agent read out the shop’s last purchase. Now a turn that leaves the listener unclear (next door, opposite, neighbour, across the road, not sure, maybe; bagal, padosi, saamne, dusri dukaan, shayad, pata nahi; बगल, पड़ोसी, सामने, शायद, पता नहीं), or a yes that only the language model heard, gets one direct question in the call’s language (new prompt in 11 languages). Only the retailer’s own plain yes verifies; no closes the call as a wrong contact; a second unclear answer gets one callback offer. 6 tests check both the verification flag and what the retailer hears (no product, number or past order); 5 of them failed on the previous build. Replayed through the live server: the direct question, then history only after “Yes, this is Modern Kirana Store.” 220 tests at the time.

**Rules first or model first? Tested on 30 simulated retailers (10 Dec).** The 12 held-out cases were too few to separate the modes, so `tools/simulate_retailers.py` builds 30 seeded goals from the workbook (plain orders, corrections, add/remove, price first, complaints, compound turns, decline, callback, wrong number, opt-out, switch to English, discount, human, interruption; one outlet in five regional). A model plays each retailer with the hidden goal; a case passes only if the placed order lines and the follow-up tasks are exactly the goal. Sarvam `sarvam-105b` plays the retailer (the free Gemini key allows only a few hundred calls a day; it hit per-minute limits); since Sarvam also reads turns in the model modes, any bias favours them. Same code, same 30 retailers:

| Mode | Fully correct | Order lines right | Follow-ups right | Wrong orders | Agent time per turn |
|---|---|---|---|---|---|
| Rules only | 5 / 30 (before the two fixes below) | 9 | 17 | 0 | 38 ms |
| Default: rules, model reads what they cannot and compound turns | **12 / 30** | 16 | 19 | 0 | 226 ms (59 model calls) |
| Model reads first | 8 / 30 | 11 | 19 | 0 | 552 ms (183 model calls) |

Decision: keep the default. Model-first made three times the model calls and was slower, and lost 6 cases the default passed (won 2). Its losses came from turns where the rules must decide (identity, a confirmation that repeats the order), which the model is not allowed to settle. The simulation found and fixed: a go-ahead that repeats the read-back (“Haan, yahi order hai. 13 pack Parachute Jasmine 200 ml. Confirm kar dijiye”) now places the order when every count, size and product is the basket's own; “8 pack nahi chahiye, 20 pack rakhiye” keeps 20; and in model-first, the identity answer and such confirmations stay with the rules (the unclear-listener fix had made model-first doubt every yes). Those two rule fixes took the default from 6 to 12 of 30. 224 tests. Transcripts: `.runtime/evaluation/sim-*-by-sarvam-105b-seed7.jsonl`.

**Pre-freeze check (10 Dec, current code).** Held-out set unchanged: rules 2/12, default 4/12, follow-ups 12/12, no wrong orders. A live-server smoke test found one more bug, in a planned gate check: “15 ki jagah 20 kar do” said while the agent was offering another product changed the offered product. Now a count correction (“X ki jagah Y”, “Y instead of X”, “Y, not X”, “X nahi, Y”) whose old number is exactly one basket line's count changes that line. 2 tests (both failed before). Replayed live: 15 → 20 on Parachute, then the repeated-order confirmation placed it. 226 tests.

**Need-first opening (10 Dec, from a review of live calls).** Every call opened with the most overdue product and a number (“9 liye the, kya 9 chahiye?”), then one cross-sell, then the total, so calls sounded alike and tended to end at two items. Now, as in the brief's sample dialogue: after the identity check the agent asks what is running low; when a product the outlet has bought comes up it gives the last purchase as context and asks for the count (new `recall` line, 11 languages), without proposing one; it suggests a product and a count only when asked (“aap hi bata do”, “kya bhejna hai?”). The single cross-sell and the full read-back stay (the brief's dialogue has both). Also fixed: “nahi bas” to an offer reads back the order (it was “not heard”). Held-out set unchanged (rules 2/12, default 4/12, no wrong orders). On the 30 simulated retailers the default went from 12 to 7 of 30; the cases lost were callback-offer bugs the new wording exposed: “हाँ… बोलो, क्या चाहिए? टाइम नहीं है” (go ahead, quickly) got a callback offer; “नहीं, अभी बात कर लो” to that offer ended the call; “callback की कोई ज़रूरत नहीं” (mixed script) booked a callback. All three fixed, 3 tests. 233 tests.

**Reduced spoken gate (10 Dec evening, build 80b7a5c).** With the deadline close, one call per surprise scenario instead of two. The user made 5 calls: R002 (Hindi → English), R059 (out of stock), R004 (complaint) passed; R061 (boxes) failed (the user ended a loop); R042 and R019 were not reached. No safety failure. The transcripts and a review of the same build showed five bugs, all fixed with tests (4 of 5 failed before): “I would like 5 packs” to an offer of 3 placed 3 (the model read it as yes; now the rules take the retailer's number for the offered product); “1 लीटर के 3 पैकेट और 5 लीटर के 2 पैकेट” to “which pack?” looped; “बेच दो” was read as the number 2; “डैमेज”/“फूटे” were not complaint words, so “हेयर क्रीम डैमेज भेजी थी” became a hair-cream order; “Parachute 500 ml 6 packs, bas itna hi” dropped the order (now it is added and read back, with no cross-sell). 238 tests.

Agreed on 9 December at 22:30 IST, when the deadline moved to the end of 10 December. Code changes stop at the freeze; after it, only slides, packaging and the video.

| When | Work | Who |
|---|---|---|
| Morning | Full spoken demo gate on the demo laptop: 12 calls from [docs/demo_gate.md](docs/demo_gate.md), Sarvam speech and sarvam-105b, scored with `python3 tools/score_gate.py`. Also the two voice checks still open: “15 ki jagah 20” on R002, and a Hindi-to-English switch followed by a refusal and a callback. Pass: 10 of 12 or better, no safety failure. | User speaks; Claude scores and reads the logs |
| Late morning | Fix only failures that are structural (not a new phrase rule), each with a test; full test run after each. | Claude |
| Midday | Freeze: `git tag demo-freeze`. Record a backup video of one clean call, following [docs/demo_script.md](docs/demo_script.md). | User records |
| Afternoon | Submission decks: Solution Presentation (at most 5 slides: architecture, technology stack, key integrations) and Scalability Approach (2–3 slides: pilot to 5 lakh retailers across geographies and languages), from B and E, downloadable as PPTX/PDF. | Claude |
| Afternoon | GitHub repository: secret scan of all history, check that `.env`, the held-out file, runtime databases and personal files are excluded, test a fresh clone, then create and push only after the user approves the name and visibility. | Claude, with user approval |
| Evening | Final check of the three submission items; buffer. | Both |

## Stages and next decisions

| Stage | Acceptance check | Status and next work |
|---|---|---|
| 1. Map the brief and data | Join the 100 retailers, 20 SKUs, 1,000 purchase-history rows and 200 distributor stock rows. | Implemented. Use the 19 scenarios actually present in the workbook. |
| 2. Strengthen the conversation (A) | Pass I1–I10 in English, Hindi and Hinglish. Preserve the original request and basket through interruptions. | All 30 interruption scripts pass. Complaints name the last order on record. Every line in the demo run sheet has been replayed through the engine. |
| 3. Capture orders and handle exceptions (A) | Check SKU, pack, whole units and stock, read back the current basket, seek explicit confirmation and produce distributor JSON once. | Core order and stock controls pass. Complaints continue the call, and callbacks and handoffs keep the draft basket. Confirmation is accepted only directly after a read-back, and every basket change triggers a fresh read-back. |
| 4. Verify the operator console (A) | Complete one Hindi and one English microphone call, download the order and recover from a speech-service failure. | Browser operation and download verified in headless Chrome; the Project brief link now serves the PDF. Live microphone calls remain (needs the user). |
| 5. Measure generalisation and naturalness | Score independently written, unseen conversations by language and scenario. Have a retailer-role reviewer improvise three live voice calls. | The saved suite is the development baseline. Build a separate labelled development set and reserve independent conversations for the final comparison. |
| 6. Write the supporting submission (B–E) | B covers architecture, speech, language understanding, inventory and the path to 500,000 outlets/day. C explains when to call, what and how much to recommend, when to cross-sell and when to escalate. D defines the engagement, productivity, conversion, order value, assortment and cost measures. E specifies rollout stages, owners and pilot exit criteria. | Done: B–E in `docs/` and combined in `docs/business-case.pdf`. Measured results, workbook facts and production assumptions are labelled separately. |
| 7. Package and rehearse | A reviewer can launch the app from a README, draw three scenarios, capture an order and rerun the tests. | README, demo run sheet, PDF and local git are in place. Remaining: a live rehearsal with a microphone. |

## How to use the results

- **The order is protected.** “Confirm” at the optional offer no longer changes R002’s ₹1,056 draft. It moves straight to the read-back.
- **The conversation is preserved.** Complaints, price questions and language switches now return to the retailer’s open request instead of replacing it.
- **Measure before adding a runtime model (roadmap).** Label turns with their intents, SKU, pack, quantity, intended basket change and expected follow-up. Keep paraphrases of the same dialogue together when splitting development and evaluation data. Hold out independently written conversations from rule and prompt tuning. Compare completed tasks, lost requests, unintended basket changes and spoken response delay under the same conditions. The current 88 scripts are visible to developers and supply a regression baseline.
- **Rehearse with a microphone.** Listen for mistranscribed brands, pack sizes and quantities. Record transcript errors separately from interpretation failures and have the reviewer rate whether each reply answered the retailer naturally. The text results above measure neither speech accuracy nor retailer experience.

## Delivery boundaries

The call desk runs locally against synthetic contact IDs and needs no paid service, account or key. Sarvam speech is optional and used only when `SARVAM_API_KEY` is set in the server's environment. The prototype produces an integration-ready order file. Live carrier calls, distributor acceptance, fulfilment and commercial uplift require a consented field pilot. Browser speech recognition needs Chrome or Edge with access to Google's speech service, and it fails on the user's Linux Chrome. The local English option works offline. Rule-based understanding covers the phrasings it has been built and tested for. Wider phrasing coverage is a production item.

## Source discrepancies

The workbook README advertises 100 stock rows and 20 scenarios. The sheets contain 200 stock rows and 19 scenarios, numbered CS01–CS19. Use the sheet contents for implementation and testing.
