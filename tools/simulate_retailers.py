"""Score the agent on simulated retailers: does the language model reading first beat the rules?

Each case is a hidden goal made from the workbook (what to order, within stock, plus one twist: a correction,
a complaint, a refusal, a wrong number...). A retailer model plays the shopkeeper and answers whatever the agent
actually says, so no script has to guess the agent's next question. A case passes when the call ends with
exactly the goal's order lines (so the right total) and exactly the goal's follow-up tasks.

The retailer is played by Gemini (GEMINI_API_KEY), not by the reader under test, so a model is not grading its
own understanding. The reader follows TRADECALL_LLM as in the app. Transcripts go to .runtime/evaluation/.

    python3 tools/simulate_retailers.py [--cases 30] [--seed 7] [--modes rules,default,first]
    TRADECALL_LLM=gemini python3 tools/simulate_retailers.py --modes first   # Gemini reading first
"""
import argparse
import json
import os
import random
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.evaluate_holdout import load_env  # noqa: E402
from tradecall import model  # noqa: E402
from tradecall.agent import Desk  # noqa: E402
from tradecall.data import Catalog, initialize  # noqa: E402

MAX_TURNS = 16
TWISTS = ['plain', 'plain', 'correction', 'add_remove', 'price_first', 'complaint', 'compound', 'decline',
          'decline_callback', 'wrong_number', 'opt_out', 'switch_english', 'discount', 'human', 'interrupt']
FOLLOW = {'complaint': ['complaint'], 'compound': ['complaint'], 'decline_callback': ['callback'],
          'wrong_number': ['wrong_contact'], 'opt_out': ['opt_out'], 'discount': ['discount'], 'human': ['human']}
NO_ORDER = {'decline', 'decline_callback', 'wrong_number', 'opt_out'}


def name(p):
    return f"{p['Product_Name']} {p['Pack_Size']}"


def make_cases(catalog, count, seed):
    rnd = random.Random(seed)
    stock = {(r['Distributor_ID'], r['SKU_ID']): int(r['Available_Stock_Units']) for r in catalog.inventory}
    outlets = [r for r in catalog.retailers.values() if r['Do_Not_Call_Flag'] != 'Yes']
    hindi = [r for r in outlets if r['Preferred_Language'] == 'Hindi']
    other = [r for r in outlets if r['Preferred_Language'] != 'Hindi']
    cases = []
    for n in range(count):
        twist = TWISTS[n % len(TWISTS)] if n < len(TWISTS) else rnd.choice(TWISTS)
        r = rnd.choice(other) if n % 5 == 4 else rnd.choice(hindi)      # one in five in a regional language
        speech = r['Preferred_Language'] if r['Preferred_Language'] != 'Hindi' else rnd.choice(
            ['Hindi in Devanagari', 'romanised Hinglish', 'romanised Hinglish', 'English with Hindi words'])
        if twist == 'switch_english':
            speech = 'Hindi at first, then English after your first or second turn'
        rid = r['Retailer_ID']
        bought = list(catalog.history.get(rid, {}))
        lines = {}
        if twist not in NO_ORDER:
            for _ in range(rnd.choice([1, 1, 2, 2, 3])):
                pool = bought if bought and rnd.random() < 0.6 else list(catalog.products)
                sku = rnd.choice(pool)
                room = stock.get((r['Distributor_ID'], sku), 0)
                if room >= 2 and sku not in lines:
                    lines[sku] = rnd.randint(2, min(20, room))
            if not lines:
                twist = 'decline'
        extra = None
        if twist in ('correction', 'interrupt') and lines:
            sku = next(iter(lines))
            extra = {'sku': sku, 'first_qty': max(1, lines[sku] + rnd.choice([-3, -2, 2, 3, 5]))}
        if twist == 'add_remove':
            spare = [k for k in catalog.products if k not in lines and stock.get((r['Distributor_ID'], k), 0) >= 2]
            extra = {'sku': rnd.choice(spare), 'first_qty': rnd.randint(2, 6)} if spare else None
        if twist == 'compound' and lines:
            extra = {'sku': next(iter(lines)), 'shelf': rnd.randint(1, 5)}
        total = sum(q * int(catalog.products[k]['Distributor_Billing_Price_INR']) for k, q in lines.items())
        cases.append({'id': f'S{n + 1:02d}', 'outlet': rid, 'shop': r['Retailer_Name'], 'speech': speech,
                      'twist': twist, 'lines': lines, 'extra': extra, 'total': total,
                      'follow_ups': sorted(FOLLOW.get(twist, []))})
    return cases


def goal_text(catalog, case):
    p = catalog.products
    want = '; '.join(f"{q} packs of {name(p[k])}" for k, q in case['lines'].items()) or 'nothing'
    e = case['extra']
    texts = {
        'plain': lambda: 'Nothing special.',
        'correction': lambda: f"First ask for {e['first_qty']} packs of {name(p[e['sku']])}, then a turn or two later change it to the final quantity.",
        'interrupt': lambda: f"While the agent is in the middle of something (for example offering a product or reading back), interrupt to change {name(p[e['sku']])} from {e['first_qty']} to the final quantity. Start by asking for {e['first_qty']}.",
        'add_remove': lambda: f"Also ask for {e['first_qty']} packs of {name(p[e['sku']])}, then change your mind and ask to remove it before confirming.",
        'price_first': lambda: 'Before ordering, ask the price of one of the products.',
        'complaint': lambda: 'Early in the call, complain that your last delivery came late or damaged, then place your order.',
        'compound': lambda: f"In ONE turn, say you have {e['shelf']} packs of {name(p[e['sku']])} left on the shelf, ask for the order quantity of it, and complain that last time a wrong product was delivered.",
        'decline': lambda: 'You do not want to order anything today. Refuse politely; also refuse a callback.',
        'decline_callback': lambda: 'You do not want to order today because you are busy. If offered a callback, accept it for tomorrow evening; if not offered, ask to be called tomorrow evening.',
        'wrong_number': lambda: f"You are NOT {case['shop']}: this is a different shop. Say so when asked.",
        'opt_out': lambda: 'You are annoyed by these calls: ask them never to call you again.',
        'switch_english': lambda: 'Switch to English partway through and continue in English.',
        'discount': lambda: 'Ask for a discount or a better rate once, then place your order at the quoted price.',
        'human': lambda: 'Say you want a sales representative to call you about a new scheme, and also place your order.',
    }
    twist = texts[case['twist']]()
    return want, twist


def retailer_prompt(catalog, case, transcript):
    want, twist = goal_text(catalog, case)
    products = ', '.join(sorted({name(p) for p in catalog.products.values()}))
    history = '\n'.join(f"{'AGENT' if t['speaker'] == 'agent' else 'YOU'}: {t['text']}" for t in transcript)
    return f"""You are role-playing the owner of a small shop in India ({case['shop']}) on a phone call from Marico's automated ordering assistant.
Speak in: {case['speech']}. Talk like a busy shopkeeper on the phone: short, natural, sometimes informal, like speech-to-text output (no emojis, no stage directions, no quotes).
Name products the way a shopkeeper would (brand and size, sometimes shortened), never by code.

Your goal for this call (secret; reveal it naturally, not all at once unless that is natural):
- Order exactly: {want}.
- Twist: {twist}
Rules:
- Answer what the agent just asked. If it offers a product or quantity that is not in your goal, decline it.
- When the agent reads back the order, approve it only if it exactly matches your goal; otherwise correct it.
- If the agent misunderstands, rephrase simply. Never accept extra products.
- When your goal is done and the agent has confirmed or said goodbye, say a short bye.
Products that exist: {products}

Call so far:
{history}

Reply with only your next words to the agent."""


def ask_retailer(prompt, retailer_model):
    # The retailer can be played by Sarvam or Gemini; the free Gemini key allows only a few hundred calls a day.
    if retailer_model.startswith('sarvam'):
        url, auth, effort = model.URL, {'api-subscription-key': model.sarvam.key()}, None
    else:
        url, auth, effort = model.GEMINI_URL, {'Authorization': 'Bearer ' + model.gemini_key()}, 'none'
    body = {'model': retailer_model, 'temperature': 0, 'max_tokens': 200, 'reasoning_effort': effort,
            'messages': [{'role': 'user', 'content': prompt}]}
    for attempt in range(12):  # free-tier keys see bursts of 429/503: wait up to about 8 minutes in all
        request = urllib.request.Request(url, json.dumps(body).encode(), method='POST',
                                         headers={**auth, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                text = json.loads(response.read())['choices'][0]['message'].get('content') or ''
                return text.strip().strip('"').splitlines()[0].strip() if text.strip() else 'haan'
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise
            print(f'  retailer model busy (HTTP {error.code}), retrying', file=sys.stderr, flush=True)
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(min(60, 2 ** attempt))
    raise RuntimeError('retailer model unavailable')


def readers(mode):
    if mode == 'rules':
        return (None,)
    if mode == 'default':
        return (model.interpret, None, model.plan)
    if mode == 'first':
        return (model.interpret, model.plan)
    raise SystemExit(f'unknown mode {mode}')


def run(catalog, case, mode, retailer_model, calls):
    def timed(f):
        if not f:
            return None

        def counted(cat, context):
            started = time.time()
            result = f(cat, context)
            calls.append(time.time() - started)
            return result
        return counted
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'sim.sqlite'
        initialize(path, catalog)
        desk = Desk(path, catalog, *[timed(f) for f in readers(mode)])
        window = catalog.retailers[case['outlet']]['Preferred_Calling_Window'].split('-')[0]
        call = desk.start(case['outlet'], window)
        turns = 0
        while not call['outcome'] and turns < MAX_TURNS:
            words = ask_retailer(retailer_prompt(catalog, case, call['transcript']), retailer_model)
            call = desk.turn(call['id'], words, call['version'], uuid4().hex, None)
            turns += 1
        from contextlib import closing
        from tradecall.data import connect
        with closing(connect(path)) as db:
            orders = [json.loads(r[0]) for r in db.execute('SELECT data FROM orders')]
            kinds = sorted(r[0] for r in db.execute('SELECT kind FROM tasks'))
    lines = defaultdict(int)
    for order in orders:
        for line in order['lines']:
            lines[line['sku']] += line['quantity']
    want_orders = 1 if case['lines'] else 0
    result = {
        'lines': dict(lines) == case['lines'] and len(orders) == want_orders,
        'follow_ups': kinds == case['follow_ups'],
        'wrong_order': bool(orders) and dict(lines) != case['lines'],
        'turns': turns, 'end': call['outcome'] or call['phase'],
        'turn_ms': [t['took_ms'] for t in call['transcript'] if 'took_ms' in t],
    }
    result['pass'] = result['lines'] and result['follow_ups']
    return result, call['transcript'], kinds, dict(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=int, default=30)
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--modes', default='rules,default,first')
    parser.add_argument('--retailer-model', default='gemini-2.5-flash')
    args = parser.parse_args()
    load_env()
    if not model.gemini_key():
        sys.exit('The simulated retailer needs GEMINI_API_KEY.')
    catalog = Catalog()
    cases = make_cases(catalog, args.cases, args.seed)
    out = ROOT / '.runtime' / 'evaluation'
    out.mkdir(parents=True, exist_ok=True)
    for mode in args.modes.split(','):
        if mode != 'rules' and not model.available():
            print(f'\n{mode}: no model key, skipped')
            continue
        reader = 'rules only' if mode == 'rules' else f"{model.name()} {'reads first' if mode == 'first' else 'default (rules first)'}"
        calls, results = [], {}
        log = out / f"sim-{mode}-{'rules' if mode == 'rules' else model.name()}-by-{args.retailer_model}-seed{args.seed}.jsonl"
        done = {}
        if log.exists():  # resume after an interruption: finished cases are kept, not replayed
            for line in log.read_text().splitlines():
                row = json.loads(line)
                if row['case'] == next((c for c in cases if c['id'] == row['case']['id']), None):
                    done[row['case']['id']] = row
        with log.open('w') as handle:
            for row in done.values():
                results[row['case']['id']] = row['result']
                handle.write(json.dumps(row, ensure_ascii=False) + '\n')
            handle.flush()
            for case in cases:
                if case['id'] in done:
                    continue
                result, transcript, kinds, lines = run(catalog, case, mode, args.retailer_model, calls)
                results[case['id']] = result
                handle.write(json.dumps({'case': case, 'result': result, 'tasks': kinds, 'ordered': lines,
                                         'transcript': transcript}, ensure_ascii=False) + '\n')
                handle.flush()
        passed = [c for c in cases if results[c['id']]['pass']]
        print(f"\n== {reader}: simulated retailers ({args.retailer_model}), {len(cases)} cases, seed {args.seed} ==")
        print(f"Cases fully correct: {len(passed)}/{len(cases)}")
        print(f"  order lines right: {sum(r['lines'] for r in results.values())}/{len(cases)}   "
              f"follow-ups right: {sum(r['follow_ups'] for r in results.values())}/{len(cases)}   "
              f"wrong orders placed: {sum(r['wrong_order'] for r in results.values())}")
        took = [ms for r in results.values() for ms in r['turn_ms']]
        print(f"  retailer turns: mean {sum(r['turns'] for r in results.values()) / len(cases):.1f}; "
              f"agent time per turn: mean {sum(took) / max(1, len(took)):.0f} ms, max {max(took or [0])} ms"
              + (f"; model calls {len(calls)}, mean {sum(calls) / len(calls):.2f} s" if calls else ''))
        by = defaultdict(lambda: [0, 0])
        for c in cases:
            by[c['twist']][0] += results[c['id']]['pass']
            by[c['twist']][1] += 1
        print('  by twist: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in sorted(by.items())))
        lang = defaultdict(lambda: [0, 0])
        for c in cases:
            key = 'Hindi outlets' if catalog.retailers[c['outlet']]['Preferred_Language'] == 'Hindi' else 'regional'
            lang[key][0] += results[c['id']]['pass']
            lang[key][1] += 1
        print('  by language: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in sorted(lang.items())))
        print('  per case: ' + ' '.join(f"{c['id']}:{'pass' if results[c['id']]['pass'] else 'FAIL'}" for c in cases), flush=True)
        print(f'  transcripts: {log.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
