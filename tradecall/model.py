"""Optional language-model fallback for turns the rules cannot parse.

The model never talks to the retailer and never changes the order. It reads one retailer turn
with the call's context and names a single structured action (an order line, yes, a price
question, a callback...). `canonical` turns that action into a plain phrase the rules already
understand, and the rules then validate it exactly as if the retailer had said it: stock,
prices, read-back and confirmation stay with the application. Used only when a model key is
set and the server is started with the model on; tests and the no-key demo never call it.

Two hosted models, both through an OpenAI-style chat-completions API, chosen by TRADECALL_LLM:
sarvam (sarvam-105b, SARVAM_API_KEY) or gemini (GEMINI_MODEL, default gemini-2.5-flash,
GEMINI_API_KEY). Unset: Sarvam when its key is set, else Gemini. Speech stays with Sarvam either way.
"""
import json
import os
import re
import threading
import urllib.error
import urllib.request

from . import sarvam
from .data import label

URL = 'https://api.sarvam.ai/v1/chat/completions'
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
TIMEOUT = float(os.environ.get('TRADECALL_MODEL_TIMEOUT', '3'))  # whole-call budget in seconds; past it the rules answer alone

ACTIONS = {
    'order': 'states products and/or quantities to add or change. qty is the TOTAL packs wanted for that SKU. '
             'A bare number answering the agent\'s "how many?" belongs to the SKU being asked about. '
             'qty is null when no exact number was said ("a few more", "same as usual"). '
             'Set boxes=true if counted in boxes, cartons, peti, dabba or cases.',
    'remove': 'takes a product out of the order.',
    'yes': 'says yes to the agent\'s last question (identity check, a suggested product, a callback offer).',
    'no': 'says no to the agent\'s last question without asking for anything else.',
    'confirm': 'approves the order the agent just read back.',
    'question': 'asks about a product: kind is price, stock or packs (which pack sizes exist).',
    'summary': 'wants the order read back, or says that is all for today.',
    'cancel': 'cancels the entire order.',
    'callback': 'asks to be called at another time (put any time they said in "when").',
    'no_callback': 'refuses a callback.',
    'decline': 'does not want to order anything today.',
    'stop': 'never wants to be called again.',
    'human': 'wants to talk to a person or sales representative.',
    'complaint': 'complains about a past order or delivery.',
    'discount': 'asks for a discount, scheme or better rate.',
    'wrong_number': 'says this is not the shop the agent asked for.',
    'insight': 'mentions a competitor or market information without ordering.',
    'who': 'asks who is calling.',
    'browse': 'asks what else is available.',
    'same_as_last': 'wants the same as last time.',
    'language': 'asks to speak in another language (put it in "language").',
    'unclear': 'anything else, or you are not sure.',
}


def gemini_key():
    return os.environ.get('GEMINI_API_KEY', '').strip()


def provider():
    """'sarvam' or 'gemini': TRADECALL_LLM if set, else Sarvam when its key is set, else Gemini."""
    chosen = os.environ.get('TRADECALL_LLM', '').strip().lower()
    if chosen in ('sarvam', 'gemini'):
        return chosen
    return 'gemini' if gemini_key() and not sarvam.available() else 'sarvam'


def name():
    if provider() == 'gemini':
        return os.environ.get('GEMINI_MODEL', '').strip() or 'gemini-2.5-flash'
    chosen = os.environ.get('TRADECALL_MODEL', '').strip()
    return chosen if chosen and chosen.lower() != 'off' else 'sarvam-105b'


def body(content, max_tokens):
    """A chat-completions request with temperature 0 and thinking off (or as low as the model allows)."""
    if provider() == 'gemini':
        # 'none' turns thinking off on 2.5 Flash; models that cannot turn it off need GEMINI_REASONING=low,
        # and their thinking tokens count against max_tokens, so leave room for them.
        effort = os.environ.get('GEMINI_REASONING', '').strip() or 'none'
        return {'model': name(), 'temperature': 0, 'reasoning_effort': effort,
                'max_tokens': max_tokens if effort == 'none' else max_tokens + 2048,
                'messages': [{'role': 'user', 'content': content}]}
    # Reasoning off: with it on, sarvam-105b took 3-7 s and sometimes spent every token thinking.
    return {'model': name(), 'temperature': 0, 'max_tokens': max_tokens, 'reasoning_effort': None,
            'messages': [{'role': 'user', 'content': content}]}


def _ask(body, timeout):
    """The reply text, or None if the model fails or takes longer than `timeout` seconds in total.

    urllib's timeout applies to each socket read, and Sarvam's replies sometimes trickle in over
    5-10 s; a voice call cannot wait that long, so the whole request gets one deadline."""
    result = {}

    def call():
        if provider() == 'gemini':
            url, auth = GEMINI_URL, {'Authorization': 'Bearer ' + gemini_key()}
        else:
            url, auth = URL, {'api-subscription-key': sarvam.key()}
        request = urllib.request.Request(url, json.dumps(body).encode(), method='POST',
                                         headers={**auth, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result['content'] = json.loads(response.read())['choices'][0]['message'].get('content') or ''
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError):
            pass
    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout)
    return result.get('content')


def available():
    if os.environ.get('TRADECALL_MODEL', '').lower() == 'off':
        return False
    return bool(gemini_key()) if provider() == 'gemini' else sarvam.available()


def prompt(catalog, context):
    products = '\n'.join(f"{sku}: {label(p)}" for sku, p in catalog.products.items())
    actions = '\n'.join(f'- {k}: the retailer {v}' for k, v in ACTIONS.items())
    return f"""You interpret ONE turn from a shop owner (retailer) on a sales call from Marico's ordering assistant.
Retailers mix Hindi, English and regional languages, in Latin or native script, with speech-recognition errors.
Choose exactly one action:
{actions}

Products (use only these SKU ids):
{products}

Rules: never invent a product or a quantity the retailer did not say. A negated number ("not 7", "7 nahi")
is not a quantity. If the turn could mean two different things, answer unclear.
Reply with JSON only: {{"action": "...", "items": [{{"sku": "P001", "qty": 15, "boxes": false}}], "kind": "", "when": "", "language": ""}}

Call so far:
{context}"""


def interpret(catalog, context, timeout=TIMEOUT):
    """The model's action for this turn as a dict, or None if it is unavailable or unsure."""
    content = _ask(body(prompt(catalog, context), 300), timeout)
    return parse(catalog, content) if content is not None else None


def parse(catalog, content):
    match = re.search(r'\{.*\}', content, re.S)
    if not match:
        return None
    try:
        action = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(action, dict) or action.get('action') not in ACTIONS or action['action'] == 'unclear':
        return None
    items = []
    for item in action.get('items') or []:
        if not isinstance(item, dict) or item.get('sku') not in catalog.products:
            continue
        qty = item.get('qty')
        qty = qty if type(qty) is int and 0 < qty <= 10000 else None
        items.append({'sku': item['sku'], 'qty': qty, 'boxes': bool(item.get('boxes'))})
    action['items'] = items
    if action['action'] in ('order', 'remove', 'question') and not items:
        return None
    return action


def canonical(catalog, action):
    """A phrase the rules parse to the same action, or None."""
    kind = action['action']
    names = [label(catalog.products[i['sku']]) for i in action['items']]
    if kind == 'order':
        return ' and '.join(name + (f" {i['qty']} {'boxes' if i['boxes'] else 'packs'}" if i['qty'] else '')
                            for name, i in zip(names, action['items']))
    if kind == 'remove':
        return f'remove {names[0]}'
    if kind == 'question':
        asked = str(action.get('kind', '')).lower()
        if asked == 'packs':
            return f"which pack sizes of {catalog.products[action['items'][0]['sku']]['Brand']}"
        return f'is {names[0]} in stock' if asked == 'stock' else f'what is the price of {names[0]}'
    if kind == 'callback':
        when = re.sub(r'[^\w\s:.]', ' ', str(action.get('when') or ''))[:40].strip()
        return f'call me back {when}'.strip()
    if kind == 'language':
        language = str(action.get('language') or '').strip().lower()
        return f'{language} please' if re.fullmatch(r'[a-z]+', language) else None
    return {'yes': 'yes', 'no': 'no', 'confirm': 'yes confirm', 'summary': 'that is all',
            'cancel': 'cancel the entire order', 'no_callback': 'no callback please', 'decline': 'not interested',
            'stop': 'do not call again', 'human': 'i want to speak to a sales representative',
            'complaint': 'i have a complaint about my last order', 'discount': 'i want a discount',
            'wrong_number': 'wrong number', 'insight': 'competitor promotion', 'who': 'who are you',
            'browse': 'what else do you have', 'same_as_last': 'same as last time'}.get(kind)


# Model-first understanding (behind a switch): the model reads most turns and proposes a plan.
PLAN_ACTIONS = dict(ACTIONS)
PLAN_ACTIONS.update({
    'observation': 'tells how much of a product is left on the shelf (qty = packs on hand); this is not an order.',
    'clarify': 'is ambiguous on one point the agent must ask about: kind "pack" (list the candidate SKUs in items), '
               'kind "quantity" (the SKU in items), or kind "product" when a quantity is said but not which product '
               '(put the number in "qty", items empty). Use this instead of guessing.',
})
PLAN_ACTIONS.pop('unclear')


def plan_prompt(catalog, context):
    products = '\n'.join(f"{sku}: {label(p)}" for sku, p in catalog.products.items())
    actions = '\n'.join(f'- {k}: the retailer {v}' for k, v in PLAN_ACTIONS.items())
    return f"""You interpret ONE turn from a shop owner (retailer) on a sales call from Marico's ordering assistant.
Retailers mix Hindi, English and regional languages, in Latin or native script, with speech-recognition errors.
List every action in the turn, in the order said, from:
{actions}

Products (use only these SKU ids):
{products}

Rules: never invent a product or quantity the retailer did not say. A negated number ("not 7", "7 nahi") is not a
quantity. If a product is named without a pack size and more than one pack could fit (check what the outlet usually
buys and what the agent is asking about), use clarify with kind "pack". A product named only in a complaint about a
past delivery ("Gold ki jagah Active aaya tha") is not what they are ordering now: if the order names no product and
the agent is not asking about one, use clarify with kind "product". One turn can hold several actions, such as a shelf
count, an order and a complaint: list them all. If you cannot tell what the retailer wants, return an empty list.
Reply with JSON only: {{"actions": [{{"action": "...", "items": [{{"sku": "P001", "qty": 6, "boxes": false}}], "kind": "", "qty": null, "when": "", "language": ""}}]}}

Call so far:
{context}"""


def plan(catalog, context, timeout=TIMEOUT):
    """A list of validated actions for this turn, or None (then the rules take the turn)."""
    content = _ask(body(plan_prompt(catalog, context), 400), timeout)
    return parse_plan(catalog, content) if content is not None else None


def parse_plan(catalog, content):
    match = re.search(r'\{.*\}', content, re.S)
    if not match:
        return None
    try:
        raw = json.loads(match.group(0))
    except ValueError:
        return None
    actions = []
    for action in (raw.get('actions') if isinstance(raw, dict) else None) or []:
        if not isinstance(action, dict) or action.get('action') not in PLAN_ACTIONS:
            continue
        items = []
        for item in action.get('items') or []:
            if isinstance(item, dict) and item.get('sku') in catalog.products:
                qty = item.get('qty')
                items.append({'sku': item['sku'], 'qty': qty if type(qty) is int and 0 < qty <= 10000 else None,
                              'boxes': bool(item.get('boxes'))})
        action['items'] = items
        qty = action.get('qty')
        action['qty'] = qty if type(qty) is int and 0 < qty <= 10000 else None
        if action['action'] == 'clarify' and action.get('kind') == 'product' and action['qty']:
            pass  # "6 more" with no product: the agent asks which product
        elif action['action'] in ('order', 'remove', 'question', 'observation', 'clarify') and not items:
            continue
        actions.append(action)
    return actions or None
