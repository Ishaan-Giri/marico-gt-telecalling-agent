# D. Business impact assessment

This section explains how the agent could improve the six measures in the brief: retailer engagement, calling productivity, order conversion, average order value, assortment penetration and cost per order.

The prototype has not been used with real retailers, so no impact has been measured yet. Each measure below separates three things:

- **What the prototype already does** (built and tested).
- **The workbook baseline** (from the synthetic data).
- **What a pilot must measure**, with a starting hypothesis to confirm or reject.

All rupee values use the workbook's distributor billing prices. Cost assumptions are marked as assumptions and should be replaced with Marico's own salary data and vendor quotes.

## Baseline from the workbook

| Fact | Value |
|---|---|
| Outlets | 100. 97 can be called; R001, R025 and R082 are do-not-call. |
| Languages | 10, led by Hindi (30 outlets) and Tamil (15). No outlet prefers English. |
| Typical order value | Mean ₹6,336, median ₹5,946 (range ₹1,212–₹17,615) |
| Purchase interval | Mean 17.8 days, so about 2.2 orders per outlet per month |
| Assortment bought | Every outlet has bought 10 of the 20 SKUs. On average 4.2 of the 5 brands. 61 outlets have never bought at least one brand. |
| Cross-sell tags | 77 outlets have a tagged opportunity: 23 trade-up from Parachute 200 ml to 500 ml, 22 Saffola Gold, 19 Livon or Set Wet, 13 Saffola Oats. |
| Calling windows | 40 outlets prefer 17:00–19:00, 29 prefer 12:00–14:00, 19 prefer 15:00–17:00 and 12 prefer 10:00–12:00. |

Running the agent's own rules over all 97 callable outlets:

- **Every outlet can get a recommendation** from its own history. The agent asks what is running low first, gives the outlet's last purchase as context when a product comes up, and suggests a product and count when the retailer asks. The median value of that suggestion is ₹912 (mean ₹1,290).
- **Every outlet gets one cross-sell offer.** The median offer value is ₹800 (mean ₹1,209).

## Impact by measure

| Measure | What the prototype already does | Pilot measure | Starting hypothesis |
|---|---|---|---|
| **Retailer engagement** | Speaks each outlet's preferred language (all 10 workbook languages plus English). Calls only inside the outlet's preferred window. Asks what the shop needs, then uses its own last purchase as context; suggests a product and a count when asked. Answers price and stock questions from live data. Logs complaints with the last order on record and carries on with the call. Honours opt-outs permanently. | Answer rate, completed-call rate, opt-out rate, retailer satisfaction (one question after the call), complaints resolved within 48 hours | Answer and completion rates at least match human telecallers. Opt-outs stay under 2% of connected calls. |
| **Calling productivity** | One agent handles any number of calls at once. Every call follows the same steps: verify, ask what is needed (recommending from history when asked), capture, read back, confirm. People only handle escalations, complaints and callbacks, each logged as a task with the draft basket. | Connected calls per day per ₹ spent; share of calls finished without a person; minutes per completed order | At least 90% of calls finish without a person. A human team then handles about one call in twenty instead of all of them. |
| **Order conversion** | Proposes a concrete quantity from history instead of asking an open question. Handles objections and side questions without losing the order in progress. A callback keeps the draft basket, so the follow-up call starts from it. | Orders per connected call, against a matched control group called by people | Not lower than the human control. Higher is likely for outlets that are overdue (99 of 100 are overdue on at least one SKU). |
| **Average order value** | Exactly one relevant cross-sell or trade-up per call, chosen from the workbook tag and the outlet's history. Always within stock. Trade-up keeps at least the same volume (10 × 200 ml becomes 4 × 500 ml). | Order value per order, and cross-sell acceptance rate | If 15% of calls accept the offer, the mean offer of ₹1,209 adds about 2.9% to the average order (₹6,336). Each accepted offer adds about ₹800 (median). |
| **Assortment penetration** | The cross-sell rule favours brands the outlet has not ordered on this call. The workbook tag takes priority, so Saffola Oats and Livon reach outlets tagged for them. | Distinct SKUs and brands bought per outlet per quarter | One additional brand per quarter for a fifth of the 61 outlets that have a brand gap. |
| **Cost per order** | Zero service spend in the demo. The production cost model is below. | All-in cost per confirmed order, against the human control | Below the human cost per order across the realistic range. Confirm with vendor quotes. |

The 15% cross-sell acceptance rate and the other hypotheses are starting points for the pilot. They are not forecasts. The pilot should report each measure separately by language and outlet segment.

## Cost per order

**Demo spend.**

- **Without a key: ₹0.** The prototype needs no account or API key.
- **With the optional Sarvam voice: about ₹3–4 per call.** That's ₹0.49 per minute of speech recognised plus ₹3 per 1,000 characters spoken. Sarvam’s ₹100 sign-up credit covers the demo.

**Production at 500,000 calls a day.** The calculation assumes a 3-minute connected call. The cost ranges per minute are assumptions, itemised in E.

| | Human telecallers (assumed) | AI agent, low range | AI agent, high range |
|---|---:|---:|---:|
| Basis | ₹30,000 a month loaded cost per telecaller, 70 connected calls a day, 22 working days | ₹1.40 per minute | ₹4.30 per minute |
| Daily cost | 7,143 telecallers: ₹97 lakh | ₹21 lakh usage + ₹2 lakh retries + ₹5 lakh escalation desk = **₹28 lakh** | ₹65 lakh + ₹6 lakh + ₹5 lakh = **₹76 lakh** |
| Cost per connected call | ₹19.50 | ₹5.60 | ₹15.20 |
| Cost per order at 40% conversion | ₹49 | ₹14 | ₹38 |
| Cost per order at 30% conversion | ₹65 | ₹19 | ₹51 |

Notes on the AI cost:

- **Escalation desk:** people handling 5% of calls, at the same rate as the telecallers.
- **Retries:** add 10% of usage.

**How to read it.** In the low case, the agent costs about 70% less per order than human telecallers. In the high case, it costs about 20% less. The biggest variables are speech recognition and telephony rates, so vendor quotes in the first stage of E settle most of the range. The model leaves out the platform build and the running team. Those are fixed costs that shrink per order as volume grows.

**Revenue side.** Assume 1,000 connected calls with a 15% cross-sell acceptance rate. That gives 150 accepted offers worth about ₹1.81 lakh at billing price (150 × the mean offer of ₹1,209). That is billing value, not profit. The 1,000 calls cost ₹5,600–₹15,200, so the cross-sell covers them only if Marico’s incremental contribution margin on those billings is at least **3.1%–8.4%** (₹5,600 ÷ ₹1.81 lakh to ₹15,200 ÷ ₹1.81 lakh). Two conditions apply. The accepted offers must be incremental: units the retailer would have bought anyway through a salesman add nothing. And the platform build and running team, left out above, come on top. Whether the calls pay for themselves is therefore a pilot measurement: incremental billing and margin in called outlets against a matched control group (E, stage 2), not a conclusion of this model.

## What the prototype already shows

These are measured in the 188 automated conversation tests, not projected:

- **No order without an explicit confirmation of the latest read-back.** That includes retailer interruptions, corrections, language switches and side questions, in English, Hindi and Hinglish.
- **No line accepted beyond the distributor's stock.** Two calls competing for the last units produce exactly one order.
- **A complaint, callback, discount request or handoff always creates a follow-up task.** Complaints link the last order on record. Callbacks and handoffs keep the draft basket.

These protect the commercial outcomes above. An order the retailer didn't intend, or one the distributor can't fill, costs more in returns and lost trust than it earns.

## Risks to the impact

- **Speech accuracy in noisy shops** and code-mixed speech is the biggest unknown. The tests use text, so they don't measure it. The pilot must measure misheard quantities and brands separately from interpretation errors.
- **Retailer trust in an automated caller.** The agent introduces itself as an automated assistant, and the pilot's satisfaction question tracks this. Retailers can ask for a person at any point.
- **Distributor fill rate.** The agent's stock check is only as fresh as the distributor's data feed. E covers moving from a daily snapshot to live stock.
