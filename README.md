# Tradevoice: AI telecalling agent for Marico General Trade

A working prototype of an outbound sales agent. It calls a General Trade retailer (simulated), verifies the outlet, speaks the retailer's preferred language, recommends from purchase history, answers price and pack questions, captures a stock-checked order, reads it back, and produces a distributor-ready JSON order once the retailer confirms.

It runs on Python's standard library and Chrome's built-in speech features: no paid service, account or API key.

## Run it

You need Python 3.10 or later and Google Chrome (or Microsoft Edge) for voice.

```bash
python3 app.py
```

Open http://127.0.0.1:8787 in Chrome, pick an outlet (R002, Modern Kirana Store, is a good start) and press **Start call**. Answer by voice with the **Microphone** button or type a reply.

Options:

- `--port 8800` uses another port.
- `--db path/to/file.sqlite3` uses another database. The default is `.runtime/desk.sqlite3`.

To start fresh, stop the server and delete `.runtime/desk.sqlite3*`. That restores the workbook's stock and clears orders, tasks and opt-outs.

**Voice notes.** Chrome's speech recognition needs an internet connection. Typing always works. If Chrome has no voice for a language, the server's eSpeak NG voice is used where it is installed. The optional offline English recogniser needs `pip install --target .runtime/voice -r requirements-voice.txt`.

## Test it

```bash
python -B -m unittest discover -s tests -v
```

68 conversation tests run in about 6 seconds against a fresh copy of the workbook. No microphone or network is needed. They cover:

- **The workbook's 19 call scenarios** (CS01–CS19).
- **Ten interruption cases in English, Devanagari Hindi and Hinglish.** The retailer interrupts, corrects, declines or asks a side question, and the basket and the open question must survive (I1–I10).
- **The brief's sample dialogue.**
- **Order safeguards:** idempotent confirmation, and two calls competing for the last stock.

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
