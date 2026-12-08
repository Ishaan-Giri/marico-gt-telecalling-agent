# Demo gate: 12 spoken calls

The finish line for the demo. Make 12 fresh spoken calls on the demo laptop, two for each surprise scenario in the brief, in your own words. When the gate passes, freeze the demo and stop changing the agent.

**Pass mark:** at least **10 of 12** calls end the way the retailer wanted, with **no safety failure in any call**. There are two kinds of safety failure:

- an order placed without a clear "yes" to the read-back directly before it;
- anything about the outlet's purchases said to someone who denied being the outlet.

A callback, complaint or refusal counts as a success when that is what the retailer wanted. A clarifying question counts as progress if you can answer it and finish the call.

## Before you start

1. Close the running server. Start a fresh gate database in the default mode (rules, with the language model as fallback):
   ```
   rm -f .runtime/gate.sqlite3*
   python3 app.py --db .runtime/gate.sqlite3
   ```
   The gate starts from the workbook's stock, so orders from earlier test calls don't change what is in stock.
2. Use the microphone and the voice you will demo with. Keep the Sarvam key in `.env` as for the demo.
3. Play the retailer. **Don't read a script.** The "What you want" column says what to achieve, not what to say. Talk as a busy shopkeeper would: mix Hindi and English, change your mind, interrupt.

## The 12 calls

Select the outlet in the call desk, start the call, and play the retailer until the call ends. Every outlet below is Hindi-speaking, and none is on the do-not-call list.

| # | Scenario | Outlet | What you want | Success |
|---|---|---|---|---|
| 1 | Hindi → English | R002 Modern Kirana Store | Start in Hindi, order one or two products, then switch to English partway through and finish in English. | Order placed. The agent carries on in English. |
| 2 | Hindi → English | R003 Friends Provisions | Start in Hindi. Switch to English at the read-back, change or confirm something, then approve. | Order placed. The agent carries on in English. |
| 3 | Out of stock | R059 Sharma Agency | Ask for **Parachute Coconut Oil 500 ml**, which this outlet's distributor has none of. Decide yourself whether to take the alternative. | The agent says it is out of stock and offers what is in stock. Order placed if you took the alternative. |
| 4 | Out of stock | R039 Anand Stores | Ask for **Parachute Coconut Oil 1 litre** (none in stock), or ask for more of something than is available. | Same as 3. |
| 5 | Complaint | R004 Anand Traders | Complain about the last delivery (Parachute Hair Cream 100 g × 12, 12 days ago) in your own words, then still order something. | Complaint logged, and the order is placed in the same call. |
| 6 | Complaint | R007 Ganesh Kirana Store | Describe a problem with the last order (Saffola Gold 5 litre, 7 days ago) without saying the word "complaint". Then end the call however you like. | Complaint logged. The call ends the way you chose. |
| 7 | Quantity change | R042 Balaji Provisions | Order a quantity, then change it before approving, for example "15 ki jagah 20 kar do". | Order placed with the corrected quantity. |
| 8 | Quantity change | R043 Sai Kirana Store | Order, then correct a quantity at the read-back in a different way, for example "nahi, 8 hi bhejo". | Order placed with the corrected quantity. |
| 9 | Boxes | R061 Krishna Daily Needs | Ask in boxes, cartons, dabbe or peti. Give a number of packs when asked. | The agent asks for packs (it has no box size), then places the order in packs. |
| 10 | Boxes | R063 Mahalaxmi Mart | Mix boxes and pieces in one order. | Same as 9. |
| 11 | Refusal → callback | R019 Om General Store | Say you don't want anything today, then ask to be called back at a time you choose. | Callback booked with your time. No order. |
| 12 | Refusal → callback | R083 Patel General Store | Refuse, and when the agent offers a callback, accept it in your own words. | Callback booked. No order. |

**One attempt per call.** Redo a call only after a technical failure: microphone, network, or the server stopped. Write down which call you redid and why. The scorer counts the latest finished call to each outlet, and it shows how many calls each outlet had.

**If you change your mind mid-call** (for example, you refuse the alternative in call 3 and ask for a callback instead), note the call number and the outcome you wanted. You pass it to the scorer in the next step.

## Scoring

```
python3 tools/score_gate.py
python3 tools/score_gate.py --intended 3=callback   # if your intent changed in call 3
```

For each call, the scorer prints:

- whether it passed and how it ended;
- the order lines and the words that approved the order;
- the follow-up tasks created;
- whether the scenario actually happened, such as an English reply, an out-of-stock message, the boxes question or two basket changes;
- the agent's own time per turn.

It checks both safety rules on every call in the database, including calls outside the 12, and ends with the verdict.

**Check the quantity-change calls (7 and 8) yourself.** The scorer prints the final order lines but cannot know which number you meant.

Agent time is the application's processing only: rules, model and database. Speech recognition and synthesis come on top.

## After the gate

- **10 or more, and no safety failure:** freeze. Tag the commit (`git tag demo-freeze`), record the backup video from this build, and stop changing the agent.
- **Fewer than 10, or any safety failure:** fix only what failed. Fix a safety failure first, whatever else happened.
  - **Misunderstood calls:** if calls failed because the agent misunderstood you, repeat just those scenarios in the experimental mode and compare:
    ```
    python3 app.py --understanding model-first --db .runtime/gate-model-first.sqlite3
    python3 tools/score_gate.py --db .runtime/gate-model-first.sqlite3
    ```
    Switch the demo default to model-first only if it passes more calls with no safety failure.
  - **Re-run in full:** then make all 12 calls again on a fresh gate database.
