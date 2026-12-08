"""Score the agent on the held-out retailer conversations, rules alone against rules plus the model.

The held-out file is written by someone else and git-ignored. This script prints only counts and
per-case pass/fail by case id: never a retailer line, checkpoint or expected value, so the
developer can run it without reading the set. Checkpoints are free text for a human reviewer and
are not scored here; the scored part is each case's expected end state.

    python3 tools/evaluate_holdout.py [retailer-holdout-v1.json] [--rules-only]
"""
import json
import os
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tradecall import model  # noqa: E402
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


def run_case(catalog, case, ask):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'holdout.sqlite'
        initialize(path, catalog)
        distributor = catalog.retailers[case['outlet']]['Distributor_ID']
        with closing(connect(path)) as db, db:
            for sku in case.get('fixture_checks', {}).get('zero_stock', []):
                db.execute('UPDATE stock SET units=0 WHERE distributor=? AND sku=?', (distributor, sku))
        desk = Desk(path, catalog, ask)
        call = desk.start(case['outlet'])
        spoken = 0
        for turn in case['turns']:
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
    }


def evaluate(catalog, cases, ask):
    calls = []

    def counted(cat, context):
        started = time.time()
        action = ask(cat, context)
        calls.append(time.time() - started)
        return action

    results = {case['id']: run_case(catalog, case, counted if ask else None) for case in cases}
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
    rules, _ = evaluate(catalog, cases, None)
    report('Rules only', rules, [])
    if '--rules-only' in sys.argv:
        return
    if not model.available():
        print('\nNo Sarvam key: the model run was skipped.')
        return
    with_model, calls = evaluate(catalog, cases, model.interpret)
    report(f'Rules + {model.NAME} fallback', with_model, calls)


if __name__ == '__main__':
    main()
