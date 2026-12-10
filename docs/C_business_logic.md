# C. Business logic

This section explains how the agent decides when to call, what to recommend, how much, when to cross-sell and when to hand over to a person. Each rule states whether it is **implemented** in the prototype or **proposed** for production. A worked example for one outlet follows the rules.

## When to call

**Implemented**

- **Eligibility.** The outlet is not flagged do-not-call in the workbook (R001, R025 and R082 are) and has not opted out during an earlier call.
- **Calling window.** A call can start only inside the outlet’s preferred window from the workbook, for example 17:00–19:00.
- **Priority.** The call list puts the most overdue outlets first. “Overdue” is the largest gap, across the outlet’s SKUs, between days since that SKU was last ordered and the outlet’s usual purchase interval.

**Proposed for production**

- Rank by expected order value multiplied by how overdue the outlet is, and fill the day’s calling capacity from the top of that list.
- Book callbacks at the time the retailer asked for. Retry unanswered calls in the next window, at most three attempts a week.
- Use the outlet’s last *order* date rather than per-SKU dates. In the synthetic data, 99 of 100 outlets show at least one SKU past its usual interval (median 26 days). That makes every outlet look due, so priority matters more than eligibility.

## What to recommend

**Implemented.** The agent proposes products the outlet has bought before, in stock at its mapped distributor (at least the minimum order quantity available). It ranks them by:

> score = days since last ordered ÷ usual purchase interval (days), + 0.25 if the brand is one of the outlet’s preferred brands

A score above 1 means the outlet is past its usual reorder point for that SKU. As in the brief's sample dialogue, the retailer leads: after the identity check the agent asks what is running low. When a product the outlet has bought comes up (“haan, Parachute ka stock kam hai”, or later in the call), the agent gives its last purchase as context and asks for the count, without proposing one: “You took 9 packs of Parachute Advansed Aloe Vera 200 ml 42 days ago. How many packs this time?” If the retailer asks the agent to suggest (“aap hi bata do”, “kya bhejna hai?”), it proposes the top-ranked product with the suggested quantity below. (Until 10 December the agent opened with the top-ranked product and a number; a review found every call then sounded alike and tended to end at two items.)

The agent never recommends a product with no stock. If the retailer asks for one, it says how many are available and offers another pack of the same product if one is in stock.

## How much to recommend

**Implemented.**

> suggested packs = ⌈ (last order quantity + average monthly quantity × usual purchase interval ÷ 30) ÷ 2 ⌉

This averages two estimates: what the outlet bought last time, and what it typically sells over one purchase interval. The result is then:

- raised to at least the minimum order quantity, and
- capped at the distributor’s available stock.

“Same as last time” offers the last quantity only up to the distributor’s stock: R004 bought 12 Saffola Active last time, the distributor holds 6, so the agent offers 6 (naming both numbers). A product out of stock is not offered at all; the agent says so and offers another pack of it if one is in stock.

The retailer’s own number always wins. The agent never pushes beyond stock and never guesses box or carton sizes: it asks for the number of individual packs, because the workbook gives no pack-per-box conversion. Vague amounts (“a few more than last time”) get a request for an exact number.

## When to cross-sell

**Implemented.** The agent makes **at most one** optional offer per call. The offer comes after the retailer’s first order line is in the basket, so the retailer’s own need is handled first. The offer must be in stock. The first rule that applies, in this priority order, decides it:

1. **Trade-up.** The outlet is tagged “Parachute 200 ml to 500 ml trade-up” and has just ordered the 200 ml pack. The agent suggests replacing it with 500 ml packs of at least the same volume (10 × 200 ml becomes 4 × 500 ml). If the distributor cannot supply that volume in 500 ml packs, no trade-up is offered: a trade-up never shrinks the order (35 × 200 ml = 7 L would need 14 × 500 ml; with 11 in stock the agent skips it and moves to the next rule).
2. **Workbook cross-sell tag.** The outlet’s tag names a product (Saffola Gold, Saffola Oats, Livon or Set Wet) from a brand not yet in the basket.
3. **Purchase history.** Another brand the outlet has bought before and has not yet ordered today.

If the retailer declines, or says “confirm” or “that’s all”, the agent drops the offer and reads back the order. Saying “confirm” is never taken as accepting the optional product.

## When to escalate

| Situation | What the agent does | Recorded for follow-up |
|---|---|---|
| Retailer asks for a person or a sales representative | Ends politely and hands over | Handoff task, with any draft basket |
| Unclear speech, or speech recognised with low confidence | Asks again; after three unclear turns without progress, hands over | Handoff task |
| Complaint about a previous order, named (“complaint”, “galat maal”) or described (“2 packet phate hue the”, “you sent Active instead of Gold”) | Logs it, tells the retailer which order is on record as their last, and continues the order in progress | Complaint task with the retailer’s words and the last order on record |
| Request for an extra discount or scheme | Quotes only the listed billing price, says a representative can discuss terms, and returns to the open question; no discount is applied | Discount task with the retailer’s words |
| Refuses the order (“kuch nahi chahiye”, “not interested”) | Offers one callback. A yes or a time (“9:45”, “kal shaam”) records it; a second refusal ends the call | Callback task if accepted; otherwise nothing |
| Cancels the whole order (“cancel the entire order”, “no order today”, “पूरा ऑर्डर कैंसिल”) | Clears the draft, says nothing will be placed, offers one callback. “Cancel it and call me tomorrow” records the callback at once. “Don’t cancel” / “cancel mat karo” changes nothing and reads the draft back | No order; callback task if accepted, without the cancelled draft |
| Rejects a number without giving one (“not 7 packs”, “not 7 packs of Parachute 500 ml”, “7 nahi chahiye”, “I don’t want 7”) | Changes nothing and asks for the quantity. “Not 7 packs, 8 packs” and “nahi, 8 kar do” correct to 8 | None |
| Asks a question in the same breath as a yes, during a read-back (“Is Livon 50 ml in stock? Yes”) | Answers the question, then reads the order back again. The yes was said before the answer, so it cannot place the order | None |
| Refuses a callback (“please do not book a callback yet”, “no callback please”) | Ends politely without a task | Nothing |
| Speech the agent could not make out, during a read-back | Asks again. The read-back can no longer be confirmed: a later “yes” gets a fresh read-back, not an order | None |
| Busy, or asks to be called later | Ends politely | Callback task with the retailer’s words (including any time they gave) and any draft basket. Turning those words into a scheduled slot is proposed for production. |
| “Don’t call again”, “don’t call me”, “मुझे कॉल मत करो” | Ends and blocks the outlet from future calls. “Don’t call me now, call me tomorrow” is about this call only: a callback, not an opt-out | Opt-out |
| Wrong number or not the retailer, even after “yes, I can hear you” (“…but this is not Modern Kirana Store”, “मैं दूसरा ट्रेडर हूँ”) | Ends without mentioning purchase history: a denial of the shop outranks any yes in the same turn | Nothing about the outlet is disclosed |
| Unclear who is listening, even after “yes” (“Yes, I work next door. You’ve reached the shop opposite Modern Kirana Store”, “haan, main bagal wali dukaan se”, “शायद”), or a yes that only the language model heard | One direct question: “Is this Modern Kirana Store itself? Please say yes or no.” Only the retailer’s own plain yes verifies; no ends the call as a wrong contact; still unclear gets one callback offer | Purchase history is never mentioned before verification |
| Says what is left on the shelf (“I only have 4 packs left”, “4 parachute bache hain”) | Records the shelf count without changing the basket, says it back, and asks how many to send. An order in the same breath (“4 bache hain, 10 bhej do”) is then taken | Shelf count kept with the call |
| Asks about confirming instead of confirming (“Can you confirm?”, “Can I confirm”, “kya confirm kar doon”) | Reads the order back and asks again; nothing is placed | Nothing |
| Stocked up but mentions a competitor’s promotion | Ends without creating an order | Market insight task |

## Worked example: R002, Modern Kirana Store, Lucknow

| Workbook fact | Value |
|---|---|
| Language, window | Hindi, 17:00–19:00 |
| Distributor | D001 |
| Usual purchase interval | 27 days |
| Preferred brands | Livon, Parachute |
| Cross-sell tag | No clear opportunity |

**When:** the most overdue SKU is Saffola Active 1 litre, last ordered 45 days ago: 45 − 27 = 18 days overdue.

**What and how much.** The top-ranked product is Parachute Advansed Aloe Vera 200 ml:

- Score: last ordered 42 days ago, so 42 ÷ 27 = 1.56, plus 0.25 because Parachute is a preferred brand, giving 1.81.
- Quantity: last order 9 packs, average monthly 9 packs, so ⌈(9 + 9 × 27 ÷ 30) ÷ 2⌉ = ⌈8.55⌉ = **9 packs**. D001 has 38, so no cap applies.

The agent opens with “आज किस सामान का स्टॉक कम है?” (“What are you running low on today?”). If the retailer says Parachute is low, it answers “आपने 42 दिन पहले Parachute Advansed Aloe Vera 200 ml के 9 पैक लिए थे। इस बार कितने पैक चाहिए?” If the retailer asks it to suggest, it proposes the 9 packs: “… क्या इस बार 9 पैक चाहिए?”

**Cross-sell.** Suppose the retailer orders Parachute Coconut Oil 500 ml instead. R002 has no cross-sell tag, so rule 3 applies: Saffola is a brand R002 has bought but not ordered today. The agent offers Saffola Active 1 litre:

- Quantity: last order 2, average monthly 4, so ⌈(2 + 4 × 27 ÷ 30) ÷ 2⌉ = **3 packs**. D001 has only 6 in stock, so the offer is well within it.

**Confirmation.** The retailer says “nahi”. The agent reads back the order in the call’s language, one sentence per line, for example “Your order is 20 packs of Parachute Coconut Oil 500 ml for ₹3,520. 7 packs of Livon Serum 50 ml for ₹588. The total is ₹4,108 at distributor billing prices.” (Hindi: “Parachute Coconut Oil 500 ml के 20 पैक, कीमत ₹3,520। …”). A single line is read without a separate price, since the total is its price. Nothing is spoken as a symbol such as “×”. It places the order only after an explicit go-ahead to that read-back: “haan”, “confirm”, or the same with more words, as in the brief’s “Haan, confirm kar dijiye” or “haan sahi hai, laga do order”. Every word of such a reply must be approval vocabulary, or the reply must repeat the read-back exactly (every count, size and product its own, as in “Haan, yahi order hai. 20 pack Parachute 500 ml. Confirm kar dijiye”); a reply with any other word is not a confirmation. A reply that leans to yes in the retailer’s own words (“हाँ कर दो, जल्दी भेजना”, “mera order confirm kar do”, “Can you confirm?”) gets one short question, “Shall I place this order now? Please say yes or no.”, and a yes to that places the order. A reply that changes or questions the order (a number, a product, “nahi”, a question) is handled as that change or question, and the order is read back again. A reply that puts the decision off (“I’ll confirm once the owner approves”, “malik se poochta hoon”, “ruko ek minute”) places nothing: the agent says the order is not placed yet and that it will wait or call back. A later yes gets a fresh read-back first, and a time books a callback whose note carries the unplaced draft. Unclear audio never confirms, and neither does a confirmation that only the language model understood. The order record keeps the retailer’s exact words.
