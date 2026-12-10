# Tradevoice: AI telecalling agent for Marico General Trade

A working prototype of an outbound sales agent. It calls a General Trade retailer (simulated), verifies the outlet, speaks the retailer's preferred language, recommends from purchase history, answers price and pack questions, captures a stock-checked order, reads it back, and produces a distributor-ready JSON order once the retailer confirms.

It runs on Python's standard library and Chrome's built-in speech features, with no account or API key needed. With a Sarvam AI key, it switches to Sarvam's Indian-language speech recognition and voices instead. That's optional and paid per use, and Sarvam's ₹100 sign-up credit covers about 25 demo calls.

## Live demo

**https://ishaan-giri.github.io/marico-gt-telecalling-agent/** opens the hosted call desk, with Sarvam voice and the language model on. It runs on a free server that sleeps when idle, so the first visit can take up to a minute.

To host your own copy: [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Ishaan-Giri/marico-gt-telecalling-agent). Render reads `render.yaml` and asks for `SARVAM_API_KEY`, which it stores as a secret; leave it blank to run on rules and browser speech.

## Try it in one click

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Ishaan-Giri/marico-gt-telecalling-agent?quickstart=1)

Click the badge and create the codespace. It installs nothing beyond Python and starts the call desk by itself. When the **Call desk** port opens in a new browser tab, pick an outlet (R002, Modern Kirana Store, is a good start) and press **Start call**. Type the retailer's replies, or use the microphone in Chrome or Edge. No API key is needed: without one, the agent runs on its rules and the browser's own speech. Calls are timed at the start of each outlet's calling window, so the demo works at any hour.

## Submission documents

- [Solution presentation](docs/slides/solution.pdf) (5 slides): architecture, technology stack and key integrations.
- [Scalability approach](docs/slides/scalability.pdf) (3 slides): from a pilot to 5 lakh retailers across geographies and languages, and why rules first keeps it cheap.
- [Business case](docs/business-case.pdf): architecture, business logic, impact and roadmap in full.

The slides are LaTeX (Beamer). Rebuild them with `cd docs/slides && pdflatex solution.tex && pdflatex scalability.tex` (run twice for page numbers).

## Run it

You need Python 3.10 or later and Google Chrome (or Microsoft Edge) for voice. Nothing to install: it uses only the standard library.

```bash
git clone https://github.com/Ishaan-Giri/marico-gt-telecalling-agent.git
cd marico-gt-telecalling-agent
python3 app.py
```

Open http://127.0.0.1:8787 in Chrome, pick an outlet (R002, Modern Kirana Store, is a good start) and press **Start call**. Answer by voice with the **Microphone** button or type a reply.

Options:

- `--port 8800` uses another port.
- `--db path/to/file.sqlite3` uses another database. The default is `.runtime/desk.sqlite3`.

To start fresh, stop the server and delete `.runtime/desk.sqlite3*`. That restores the workbook's stock and clears orders, tasks and opt-outs.

**Better Indian-language voice (optional, Sarvam AI).** Create a key at Sarvam and save it in a private `.env` file. That file is git-ignored and readable only by you. The server reads it at start-up:

```bash
cp .env.example .env && chmod 600 .env   # once; then put your key after SARVAM_API_KEY=
python3 app.py                           # prints "Loaded from .env: SARVAM_API_KEY" and "Sarvam speech: on"
```

A variable exported in the terminal (`export SARVAM_API_KEY=...`) overrides `.env`. Keys never go in tracked files or in chat. The server prints only the names of the keys it loaded.

The console then defaults to **Sarvam voice**:

- **Listening.** After each agent reply the microphone listens. When the retailer pauses, the audio is transcribed by Sarvam (Saaras v4, with Marico brand names as key terms) and sent as the turn, hands-free.
- **Speaking.** Replies are spoken by a Sarvam voice (Bulbul v3, speaker `priya`), streamed over a kept-open websocket. Speech starts about 1–2 seconds after the reply appears. Sarvam's whole-reply request takes about as long as the speech itself (10–17 s for a read-back), so it is used only as a fallback.
- **Cost.** About ₹3–4 per demo call: ₹0.49 per minute of speech recognised, plus ₹3 per 1,000 characters spoken.
- **Gaps.** Assamese has no Sarvam voice, so it uses the free path.
- **Failures.** If Sarvam fails (bad key, no credit, no network), the console says why and typing still works.
- **Overrides.** `SARVAM_SPEAKER`, `SARVAM_PACE`, `SARVAM_TTS_MODEL`, `SARVAM_STT_MODEL`, `SARVAM_STT_MODE`, and `SARVAM_STT_LANGUAGE`. By default the language is auto-detected; set it to `call` to force the call's language.

**Language model (optional, uses the same Sarvam key).** When the rules cannot make sense of a turn, the server asks Sarvam's `sarvam-105b` (reasoning off, about 0.4 s) what the retailer meant. A turn that says several things at once (a shelf count, an order and a complaint) goes to the model whole, with the open question and the basket, and it lists each action. The rules check every action as if the retailer had said it in plain words: the product and number must be in the retailer's words or be the one being asked about, then stock, price and the read-back apply as usual. It cannot change prices or stock, and it cannot place an order: a confirmation it reads gets a fresh read-back. Start with `--no-model` for rules only, or `--understanding model-first` to let the model plan most turns (an experiment: on the held-out set it did not beat the fallback; on 30 simulated retailers it completed 8 cases exactly against 12 for the default, with three times the model calls and about 0.55 s a turn). To rerun that comparison: `python3 tools/simulate_retailers.py --retailer-model sarvam-105b` (needs a key; a model plays each retailer with a hidden goal). The server prints `Language model: on` or `off`. On a held-out set of 12 retailer conversations written by someone else and never read during development, rules alone end 2 of 12 cases in exactly the expected state (orders, lines, total and follow-up tasks); rules plus the model end 4 of 12 (the same 4 with compound turns read whole, 9 Dec). Follow-up tasks are right in 12 of 12 instead of 9. Neither places a wrong order. Model calls took 0.36 s on average (0.48 s at most). To re-score: `python3 tools/evaluate_holdout.py` (prints counts only, never the conversations).

**Gemini as an alternative model (optional).** Set `GEMINI_API_KEY` in `.env` and start with `python3 app.py --llm gemini` (or `TRADECALL_LLM=gemini`); `GEMINI_MODEL` picks the model (default `gemini-2.5-flash`). Speech stays with Sarvam. Measured on the same held-out set (9 Dec, default mode, no wrong orders in any run): sarvam-105b 4/12 at 0.60 s a call; gemini-2.5-flash 2/12 within the 3 s budget a live call allows (1.8 s mean, many calls cut off), and 4/12, the same cases, only when given 10 s (5.5 s mean); gemini-2.5-flash-lite 2/12, no better than rules alone, at 0.3 s. So Sarvam stays the default and Gemini is a tested backup provider. To compare: `TRADECALL_LLM=gemini python3 tools/evaluate_holdout.py --default-only`.

**Voice notes.** Chrome's speech recognition needs an internet connection. Typing always works. If Chrome has no voice for a language, the server's eSpeak NG voice is used where it is installed. The optional offline English recogniser needs `pip install --target .runtime/voice -r requirements-voice.txt`.

## Test it

```bash
python -B -m unittest discover -s tests -v
```

240 tests run in about 35 seconds against a fresh copy of the workbook. No microphone, network or API key is needed. They cover:

- **The workbook's 19 call scenarios** (CS01–CS19).
- **Ten interruption cases in English, Devanagari Hindi and Hinglish.** The retailer interrupts, corrects, declines or asks a side question, and the basket and the open question must survive (I1–I10).
- **The brief's sample dialogue.**
- **20 retailer wordings from our own review** that earlier tests missed: “10 dabbe”, “make it 20, not 15”, described complaints, refusal then callback, “10 litre”, “same as last time”, “not 7 packs”, “Is Livon in stock? Yes” during a read-back, “don’t call me”, “cancel it and call me tomorrow”. Every test also checks that “updated” is said only when the basket changed.
- **Order safeguards:** idempotent confirmation, and two calls competing for the last stock.
- **The Sarvam speech integration**, checked against a local stand-in for the Sarvam API (9 tests). No real key or credit is used.

**Spoken-call gate.** The text tests don't measure speech or unscripted wording. The demo's finish line is [docs/demo_gate.md](docs/demo_gate.md): 12 fresh spoken calls, two per surprise scenario, scored from the call database with `python3 tools/score_gate.py`.

## What's in the console

| Page | What it shows |
|---|---|
| Call desk | Live call: transcript, basket, retailer context, microphone and replay |
| Product catalogue | The 20 SKUs with live distributor stock |
| Order register | Confirmed orders, each downloadable as JSON |
| Follow-ups | Callbacks, complaints, discount requests and handoffs logged during calls |
| Scenario testing | Draws three random workbook scenarios for a live test |

**Project brief** (top right) opens the combined PDF of deliverables B–E.

## Deliverables

| | Document |
|---|---|
| A | This prototype. The demo run sheet is [docs/demo_script.md](docs/demo_script.md). |
| B | [Product and technology architecture](docs/B_architecture.md) |
| C | [Business logic](docs/C_business_logic.md) |
| D | [Business impact assessment](docs/D_business_impact.md) |
| E | [Future roadmap](docs/E_roadmap.md) |
| | [All of B–E as one PDF](docs/business-case.pdf) |

## Code map

| Path | Purpose |
|---|---|
| `app.py` | Local web server and JSON API |
| `tradecall/data.py` | Reads the Excel workbook directly; SQLite stock ledger; recommendation and cross-sell rules |
| `tradecall/nlu.py` | Text normalisation (numbers, Hinglish, sizes), intent matching, product grounding |
| `tradecall/agent.py` | Conversation state machine, basket, read-back, confirmation and order record |
| `tradecall/languages.py` | Spoken replies in 11 languages |
| `tradecall/voice.py` | Optional local speech (eSpeak NG, PocketSphinx) |
| `web/` | Call console |
| `tests/` | Conversation and order-safety tests |
| `Marico_Synthetic_Data.xlsx` | The supplied synthetic workbook, read as-is |

## Limits

- **Calls are simulated.** Contacts are synthetic IDs, and no real phone call is made.
- **Rules understand the phrasings they've been built and tested for.** How the agent handles wordings nobody has tried yet is not measured; E sets out the held-out evaluation that would measure it.
- **Speech accuracy in real shops hasn't been measured.** The tests use text.
- **Box quantities aren't converted.** The workbook gives no pack-per-box conversion, so the agent asks for individual packs.
- **The workbook differs from its own README.** The README says 100 stock rows and 20 scenarios; the sheets contain 200 and 19. The prototype uses the sheet contents.
