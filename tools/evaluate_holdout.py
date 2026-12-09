"""Score the agent on the held-out retailer conversations, rules alone against rules plus the model.

The held-out file is written by someone else and git-ignored. This script prints only counts and
per-case pass/fail by case id: never a retailer line, checkpoint or expected value, so the
developer can run it without reading the set. Checkpoints are free text for a human reviewer and
are not scored here; the scored part is each case's expected end state.

Two runners:
- fixed script (the baseline): every scripted line is said in order, whatever the agent asked.
- cue-following (--follow-cues): before each scripted line, a blind evaluator (the language model,
  acting only as the test runner) reads that line's cue and the agent's last reply and decides
  whether the retailer would say the line now. If not, the runner may give one neutral reply:
  "yes" to the identity check, or "no" to an optional product offer. It never confirms an order,
  never invents content, and inserts at most three replies per call.

    python3 tools/evaluate_holdout.py [retailer-holdout-v1.json] [--rules-only] [--follow-cues]
"""
import json
import os
import re
import urllib.request
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tradecall import model, sarvam  # noqa: E402
from tradecall.agent import Desk  # noqa: E402
from tradecall.data import Catalog, connect, initialize  # noqa: E402

# Follow-up labels in the set, matched loosely to the agent's task kinds.
KINDS = {'callback': 'callback', 'call back': 'callback', 'complaint': 'complaint', 'human': 'human',
         'handoff': 'human', 'hand-off': 'human', 'escalat': 'human', 'representative': 'human',
         'discount': 'discount', 'insight': 'insight', 'opt': 'opt_out', 'do-not-call': 'opt_out',
         'do_not_call': 'opt_out', 'dnc': 'opt_out', 'wrong': 'wrong_contact'}


def kind_of(text):
    text = text.lower()
    return next((kind for key, kind in KINDS.items() if key in text), None)


def load_env():
    env = ROOT / '.env'
    if env.exists():
        for line in env.read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip())


WAITING = {'identity': 'awaiting identity', 'quantity': 'awaiting quantity', 'disambiguate': 'awaiting pack choice',
           'review': 'awaiting confirmation', 'suggestion': 'awaiting yes/no to an offer', 'cross': 'awaiting yes/no to an offer',
           'alternative': 'awaiting yes/no to an offer', 'repeat': 'awaiting yes/no to an offer',
           'shopping': 'awaiting what they need', 'callback_offer': 'awaiting a callback answer'}
OPTIONAL_OFFERS = ('suggestion', 'cross', 'alternative', 'repeat')
MAX_INSERTED = 3


def neutral(case, word):
    english = 'english' in str(case.get('retailer_language', '')).lower()
    return {'yes': 'yes' if english else 'haan ji', 'no': 'no' if english else 'nahi'}[word]


def runner_move(turn, call):
    """The blind evaluator's choice before a scripted line: 'say', or a neutral 'yes'/'no'."""
    allowed = ['say'] + (['yes'] if call['phase'] == 'identity' else []) + (['no'] if call['phase'] in OPTIONAL_OFFERS else [])
    if len(allowed) == 1:
        return 'say'
    agent = call['transcript'][-1]['text']
    question = f"""You run a scripted test phone call. You play the retailer; an AI sales agent calls them.
The retailer's next scripted line is to be said at this point in the call: "{turn['cue']}"
The line is: "{turn['say']}"
The agent has just said: "{agent}"
Should the retailer say the scripted line now? Answer SAY if the agent's last message is the point the cue
describes, if the line itself answers what the agent asked, or if you are unsure."""
    if 'yes' in allowed:
        question += "\nAnswer YES if the agent is only checking who it is speaking to, the cue is for a later point, and the line does not answer that check."
    if 'no' in allowed:
        question += "\nAnswer NO if the agent is offering an optional product that the cue and line do not mention, so the retailer would first decline it."
    question += '\nReply with one word: ' + ', '.join(a.upper() for a in allowed) + '.'
    body = {'model': model.NAME, 'temperature': 0, 'max_tokens': 20, 'reasoning_effort': None,
            'messages': [{'role': 'user', 'content': question}]}
    request = urllib.request.Request(model.URL, json.dumps(body).encode(), method='POST',
                                     headers={'api-subscription-key': sarvam.key(), 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            word = json.loads(response.read())['choices'][0]['message'].get('content') or ''
    except Exception:
        return 'say'
    found = re.findall(r'[a-z]+', word.lower())
    return next((w for w in found if w in allowed), 'say')


def run_case(catalog, case, ask, follow_cues=False):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'holdout.sqlite'
        initialize(path, catalog)
        distributor = catalog.retailers[case['outlet']]['Distributor_ID']
        with closing(connect(path)) as db, db:
            for sku in case.get('fixture_checks', {}).get('zero_stock', []):
                db.execute('UPDATE stock SET units=0 WHERE distributor=? AND sku=?', (distributor, sku))
        desk = Desk(path, catalog, *ask) if isinstance(ask, tuple) else Desk(path, catalog, ask)
        call = desk.start(case['outlet'])
        spoken = inserted = 0
        for turn in case['turns']:
            while follow_cues and not call['outcome'] and inserted < MAX_INSERTED:
                move = runner_move(turn, call)
                if move == 'say':
                    break
                call = desk.turn(call['id'], neutral(case, move), call['version'], uuid4().hex, None)
                inserted += 1
            if call['outcome']:
                break
            call = desk.turn(call['id'], turn['say'], call['version'], uuid4().hex, None)
            spoken += 1
        with closing(connect(path)) as db:
            orders = [json.loads(r[0]) for r in db.execute('SELECT data FROM orders')]
            kinds = sorted(r[0] for r in db.execute('SELECT kind FROM tasks'))
    expected = case['expected_end']
    lines = {}
    for order in orders:
        for line in order['lines']:
            lines[line['sku']] = lines.get(line['sku'], 0) + line['quantity']
    total = sum(order['total_inr'] if 'total_inr' in order else sum(x['line_value_inr'] for x in order['lines'])
                for order in orders)
    wanted_kinds = [kind_of(x) for x in expected['follow_ups']]
    return {
        'orders': len(orders) == expected['confirmed_orders'],
        'lines': lines == {k: int(v) for k, v in expected['order_lines_in_sellable_units'].items()},
        'total': round(total) == round(expected['billing_total_inr']),
        'follow_ups': sorted(wanted_kinds) == kinds,
        'unmapped_labels': wanted_kinds.count(None),
        'wrong_order': bool(orders) and (len(orders) != expected['confirmed_orders'] or lines != {
            k: int(v) for k, v in expected['order_lines_in_sellable_units'].items()}),
        'unheard_turns': len(case['turns']) - spoken,
        'inserted': inserted,
        'held': call.get('held_confirmations', 0),
        'turn_ms': [x['took_ms'] for x in call['transcript'] if 'took_ms' in x],
        'end': f"closed: {call['outcome']}" if call['outcome'] else WAITING.get(call['phase'], call['phase']),
    }


def evaluate(catalog, cases, ask, follow_cues=False):
    calls = []

    def timed(function):
        def counted(cat, context):
            started = time.time()
            action = function(cat, context)
            calls.append(time.time() - started)
            return action
        return counted if function else None

    wrapped = tuple(timed(f) for f in ask) if isinstance(ask, tuple) else timed(ask)
    results = {case['id']: run_case(catalog, case, wrapped, follow_cues) for case in cases}
    return results, calls


def report(name, results, calls):
    checks = ('orders', 'lines', 'total', 'follow_ups')
    passed = [cid for cid, r in results.items() if all(r[c] for c in checks)]
    print(f'\n== {name} ==')
    print(f"Cases fully correct: {len(passed)}/{len(results)}")
    for check in checks:
        print(f"  {check:11} correct: {sum(r[check] for r in results.values())}/{len(results)}")
    print(f"  wrong orders placed: {sum(r['wrong_order'] for r in results.values())}")
    print(f"  cases ended before the script's last line: {sum(r['unheard_turns'] > 0 for r in results.values())}")
    ends = {}
    for r in results.values():
        ends[r['end']] = ends.get(r['end'], 0) + 1
    print('  where calls ended: ' + ', '.join(f'{k} {v}' for k, v in sorted(ends.items(), key=lambda x: -x[1])))
    if any(r['inserted'] for r in results.values()):
        print(f"  neutral replies inserted by the runner: {sum(r['inserted'] for r in results.values())}")
    held = sum(r['held'] for r in results.values())
    if held:
        print(f"  confirmations read by the model and held for an explicit yes: {held} "
              f"(in calls ending awaiting confirmation: {sum(r['held'] > 0 and r['end'] == 'awaiting confirmation' for r in results.values())})")
    took = [ms for r in results.values() for ms in r['turn_ms']]
    if took:
        print(f"  agent time per turn (retailer finished to reply ready, before speech): mean {sum(took) / len(took):.0f} ms, max {max(took)} ms")
    if calls:
        print(f"  model calls: {len(calls)}, mean {sum(calls) / len(calls):.2f} s, max {max(calls):.2f} s")
    print('  per case: ' + ' '.join(f"{cid}:{'pass' if cid in passed else 'FAIL[' + ','.join(c for c in checks if not results[cid][c]) + ']'}"
                                    for cid in results))
    unmapped = sum(r['unmapped_labels'] for r in results.values())
    if unmapped:
        print(f'  note: {unmapped} expected follow-up label(s) did not match a known task kind')
    return len(passed)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    path = Path(args[0]) if args else ROOT / 'retailer-holdout-v1.json'
    cases = json.loads(path.read_text())['cases']
    load_env()
    catalog = Catalog()
    follow = '--follow-cues' in sys.argv
    if follow and not sarvam.available():
        sys.exit('--follow-cues needs a Sarvam key for the blind evaluator.')
    runner = 'cue-following runner' if follow else 'fixed script'
    rules, _ = evaluate(catalog, cases, None, follow)
    report(f'Rules only, {runner}', rules, [])
    if '--rules-only' in sys.argv:
        return
    if not model.available():
        print('\nNo Sarvam key: the model run was skipped.')
        return
    for name, ask in understanding_modes():
        with_model, calls = evaluate(catalog, cases, ask, follow)
        report(f'{name}, {runner}', with_model, calls)


def understanding_modes():
    yield f'Rules + {model.NAME} fallback', model.interpret
    yield f'Rules + {model.NAME} fallback, compound turns read whole (default)', (model.interpret, None, model.plan)
    yield f'{model.NAME} model-first (fallback kept)', (model.interpret, model.plan)


if __name__ == '__main__':
    main()
