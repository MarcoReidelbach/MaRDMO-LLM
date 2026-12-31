'''The review: the model checks the finished documentation against the paper, and what comes of it.

Three checks, each made several times (``MARDMO_LLM['review_passes']``); what
most passes name counts:

- *delete*: items that do not belong in the documentation (a result of the
  analysis, a model only cited, a task not computed, a model that is another
  form of a documented one).  They are taken out, and the user can restore
  them, by group (the same reason on the same page).
- *formulas*: formulas that differ from the paper, or copy a misprint of it.
  What differs is looked at a second time in the images of its page, without
  saying which of the two versions is the documentation's (:func:`_looks`).
- *quantities*: quantities with a wrong meaning, item, definition or property.

Formulas and quantities are suggestions: nothing changes until the user
accepts one.  Measured on the runs of 24 papers, the first check is right
often enough to act on; the others are not.

:func:`review` asks the model and keeps what it found with the result, whose
documentation stays whole.  :func:`applied` makes the documentation of the
user's decisions from it, every time anew, so that a decision can be taken
back.
'''
import base64
import copy
import hashlib
import json
import math
import re
from collections import Counter

from django.utils.translation import gettext as _

from . import lint, pages, prompts
from .backends import send_all
from .neutral import _references
from .provenance import pages as pages_of
from .provenance import verify
from .symbols import unlisted

FORMULAS, QUANTITIES = 8, 25
'''Formulas and quantities one request gets.'''

USES = 6
'''Uses of a quantity a request names.'''

LOOKS = (0, 1)
'''The second looks at a formula: the two versions change places.'''

SECTIONS = {'delete': (1, 5), 'formulas': (3,), 'quantities': (3, 4)}
'''The sections of the guide each check gets.'''

MODEL, FORMULATION, QUANTITY, TASK = lint.MODEL, lint.FORMULATION, lint.QUANTITY, lint.TASK
REMOVABLE = (MODEL, FORMULATION, QUANTITY, TASK)
QUESTIONS = ('D1', 'D2', 'D3', 'D4')
MERGE = 'D4'
ACCEPT, REJECT = 'accept', 'reject'
OTHER = {'is-dimensional': 'is-dimensionless', 'is-dimensionless': 'is-dimensional'}

_ROW = re.compile(r'(.+) #(\d+)')
_DIMENSION = re.compile(r'\b(non-?dimensional|dimensionless|dimensional)\b', re.IGNORECASE)


# what the model is asked

def _rules(numbers):
    '''The sections *numbers* of the guide.'''
    parts = re.split(r'(?m)^(?=## \d+\. )', prompts.guide())
    return '\n'.join(part for part in parts if (match := re.match(r'## (\d+)\.', part)) and int(match[1]) in numbers)


def _answers(item):
    return item.get('answers') or {}


def _elements(item):
    '''``[(symbol, quantity ID, its text)]`` of the symbols of a formula.'''
    found = []
    for row in (item.get('blocks') or {}).get('element') or []:
        stands = row.get('Element Quantity')
        stands = stands if isinstance(stands, dict) else {'id': stands}
        found.append((row.get('Element Symbol'), stands.get('id'), stands.get('text')))
    return found


def _formulas(items):
    '''The formulas of *items* as the check gets them.'''
    names = {item['id']: _answers(item).get('Name') or '' for item in items}
    return [{'id': item['id'], 'name': _answers(item).get('Name'), 'formula': _answers(item)['Formula'],
             'symbols': {symbol: text or names.get(identifier) or identifier
                         for symbol, identifier, text in _elements(item)},
             'long description': _answers(item).get('Long Description')}
            for item in items if _answers(item).get('Formula')]


def _quantities(items):
    '''The quantities of *items* with the formulas and symbols that use them, in the order of their use.'''
    by_id, used, texts = {item['id']: item for item in items}, {}, {}
    for item in items:
        for symbol, identifier, text in _elements(item):
            if not identifier:
                continue
            texts.setdefault(identifier, text)
            place = {'symbol': symbol}
            if item['id'] == identifier:
                place['formula'] = 'its own definition'
            else:
                place |= {'in': f'{item["id"]} {_answers(item).get("Name") or ""}'.strip(),
                          'formula': _answers(item).get('Formula')}
            used.setdefault(identifier, []).append(place)
    order = [key for key in used if by_id.get(key, {}).get('section', QUANTITY) == QUANTITY]
    order += [key for key, item in by_id.items() if item.get('section') == QUANTITY and key not in used]
    found = []
    for key in order:
        answers, entry = _answers(by_id.get(key, {})), {'id': key}
        if answers:
            entry |= {name: answers[name] for name in ('Name', 'Description', 'QorQK', 'Properties', 'Formula',
                                                       'Long Description') if answers.get(name)}
        else:
            entry['reused'] = texts.get(key) or 'text not shown'
        found.append(entry | {'used': used.get(key, [])[:USES]})
    return found


def _parts(values, size):
    return [values[start:start + size] for start in range(0, len(values), size)]


def _requests(document, transcript, model, effort, max_tokens):
    '''``[(check, request)]`` of one pass.'''
    items = document['items']
    parts = [('delete', 'documentation', {'items': items})]
    parts += [('formulas', 'formulas', part) for part in _parts(_formulas(items), FORMULAS)]
    parts += [('quantities', 'quantities', part) for part in _parts(_quantities(items), QUANTITIES)]
    return [(check, {
        **prompts.base_request(model, effort, max_tokens),
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': f'<paper>\n{transcript}\n</paper>', 'cache_control': {'type': 'ephemeral'}},
            {'type': 'text', 'text': f'<{tag}>\n{json.dumps(part, ensure_ascii=False)}\n</{tag}>\n\n'
                                     f'<rules>\n{_rules(SECTIONS[check])}\n</rules>\n\n{prompts.question(check)}'},
        ]}],
    }) for check, tag, part in parts]


def requests_of(formulas, quantities, passes):
    '''How many requests the checks of a documentation take (without the second looks), for the estimate.'''
    return passes * (1 + math.ceil(formulas / FORMULAS) + math.ceil(quantities / QUANTITIES))


def _whole(text):
    '''*text* (JSON) with every backslash of a TeX command doubled that the model wrote only once.

    A single one is no JSON (``\\(``, ``\\}``), or it is read as something
    else (``\\frac`` as a form feed and "rac").  Quotes, line breaks and
    characters by their number (``\\u00e9``) stay.
    '''
    return re.sub(r'\\(["\\/n]|u[0-9a-fA-F]{4})|\\', lambda match: match[0] if match[1] else r'\\', text)


def _parsed(response, key):
    '''The list *key* of the JSON in *response*, or ``None`` if it has none.'''
    text = ''.join(block['text'] for block in response.get('content', []) if block.get('type') == 'text')
    found = re.search(r'\{.*\}', text, re.DOTALL)
    try:
        entries = json.loads(_whole(found[0]), strict=False)[key]
    except (TypeError, ValueError, KeyError):
        return None
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else None


def _agreed(found, passes, kind):
    '''``{item ID: finding}`` of what more than half of the passes name.

    *found* has a list of findings per pass.  The finding kept is the first
    one with what most of them say (*kind*: its verdict or question).
    '''
    by_item = {}
    for findings in found:
        for identifier, finding in {finding['id']: finding for finding in reversed(findings)}.items():
            by_item.setdefault(identifier, []).append(finding)
    agreed = {}
    for identifier, findings in by_item.items():
        if len(findings) > passes / 2:
            most = Counter(finding.get(kind) for finding in findings).most_common(1)[0][0]
            agreed[identifier] = next(finding for finding in findings if finding.get(kind) == most)
    return agreed


def _claimed_pages(claims):
    '''``{item ID: page}`` where the claims found an item; the claim of its formula goes first.'''
    found = {}
    for claim in claims:
        page = claim.get('page_found') or (claim.get('evidence') or {}).get('page')
        if page and (claim.get('key') == 'Formula' or claim.get('item') not in found):
            found[claim.get('item')] = page
    return found


def _joined(formula):
    return '; '.join(formula) if isinstance(formula, list) else str(formula or '')


def _plain(formula):
    '''*formula* without what only spaces it.'''
    return lint._SPACES.sub('', formula)


def _swapped(identifier, turn):
    '''Whether the paper's version comes first: drawn by the ID, the other way round in the second look.'''
    return (hashlib.sha256(identifier.encode()).digest()[0] + turn) % 2 == 1


def _look(number, images, cases, turn, model, effort, max_tokens):
    '''The request that shows a page and asks which version of each formula is printed there.'''
    lines = []
    for count, (identifier, ours, theirs) in enumerate(cases, 1):
        first, second = (theirs, ours) if _swapped(identifier, turn) else (ours, theirs)
        lines.append(f'{count}.\nA: {first}\nB: {second}')
    text = prompts.question('look').replace('{page}', str(number)).replace('{cases}', '\n\n'.join(lines))
    return {**prompts.base_request(model, effort, max_tokens), 'messages': [{'role': 'user', 'content': [
        *({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png',
                                       'data': base64.standard_b64encode(image).decode('ascii')}} for image in images),
        {'type': 'text', 'text': text}]}]}


def _seen(entries, cases, turn):
    '''``{item ID: what a look found printed}``: ``paper``, ``documentation`` or another answer.'''
    seen = {}
    for entry in entries or []:
        try:
            identifier = cases[int(entry['n']) - 1][0]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        printed = entry.get('printed')
        if printed in ('A', 'B'):
            printed = 'paper' if (printed == 'A') == _swapped(identifier, turn) else 'documentation'
        seen[identifier] = printed
    return seen


def _looks(flagged, items, where, pdf, images_of, ask, model, effort, max_tokens):
    '''Those of the *flagged* formulas whose version of the paper is what is printed on their page.

    A formula stays if a look finds the paper's version, and none the
    documentation's, no difference, or only a condition that differs.  One
    whose page is not known stays as well, one whose page cannot be shown
    goes.
    '''
    by_page = {}
    for identifier, finding in flagged.items():
        if identifier in where:
            ours = _joined(_answers(items[identifier]).get('Formula'))
            by_page.setdefault(where[identifier], []).append((identifier, ours, finding.get('paper')))
    jobs = []
    for number, cases in sorted(by_page.items()):
        try:
            images = images_of(pdf, number)
        except pages.PagesError:
            continue
        jobs += [(cases, turn, _look(number, images, cases, turn, model, effort, max_tokens)) for turn in LOOKS]
    printed = {}
    for (cases, turn, __), response in zip(jobs, ask([request for __, __, request in jobs]), strict=True):
        for identifier, seen in _seen(_parsed(response, 'seen'), cases, turn).items():
            printed.setdefault(identifier, set()).add(seen)
    return {identifier: finding for identifier, finding in flagged.items()
            if identifier not in where or ('paper' in printed.get(identifier, ())
                                           and not {'documentation', 'same', 'condition'} & printed[identifier])}


# what it found

def _quoted(quote, page, texts):
    '''Whether *quote* is in the paper, and where it starts; the parts of a shortened one ("… ... …") one by one.'''
    parts = [part for part in re.split(r'\s*(?:\.\.\.|…|\[…\]|\\ldots)\s*', quote) if re.search(r'\w', part)]
    found = [verify({'quote': part, 'page': page}, texts) for part in parts]
    return bool(found) and all(verified for verified, __ in found), found[0][1] if found else None


def _removals(agreed, items, transcript):
    '''The findings of the check *delete*, with the page their quote was found on.'''
    texts, found = pages_of(transcript), []
    for identifier, finding in agreed.items():
        question, into = finding.get('question'), finding.get('into')
        section = items[identifier].get('section')
        if question not in QUESTIONS or section not in REMOVABLE:
            continue
        if question == MERGE:
            target = items.get(into) or {}
            if section != MODEL or into == identifier or target.get('section') != MODEL or not target.get('answers'):
                continue
        page = finding.get('page') if isinstance(finding.get('page'), int) else None
        quote = str(finding.get('quote') or '').strip()
        verified, page_found = _quoted(quote, page, texts)
        found.append({'id': identifier, 'question': question, 'into': into if question == MERGE else None,
                      'quote': quote, 'verified': verified, 'page': page_found or page,
                      'reason': str(finding.get('reason') or '').strip()})
    return found


def _dimension(text, properties):
    '''The property *text* asks for in place of the one in *properties*: ``(old, new)``, or ``None`` if unclear.'''
    named = {'is-dimensional' if word.lower() == 'dimensional' else 'is-dimensionless'
             for word in _DIMENSION.findall(text or '')}
    if len(named) != 1 or re.search(r'\bnot\b', text):
        return None
    [new] = named
    return (OTHER[new], new) if OTHER[new] in properties and new not in properties else None


def _suggestions(formulas, quantities, items, where):
    '''What the user may accept: ``change`` is what accepting does (``None``: the user changes it after the import).'''
    found = []
    for identifier, finding in formulas.items():
        answers, right = _answers(items[identifier]), str(finding.get('right_formula') or '').strip()
        current = answers.get('Formula') or []
        if not right or _plain(right) == _plain(_joined(current)):
            continue
        symbols = [symbol for symbol, __, __ in _elements(items[identifier]) if symbol]
        lacked = unlisted(_joined(current), symbols)
        found.append({'key': f'formula-{identifier}', 'kind': 'formula', 'id': identifier,
                      'verdict': finding.get('verdict'), 'page': where.get(identifier),
                      'place': finding.get('place'),
                      'reason': finding.get('neighbour' if finding.get('verdict') == 'misprint' else 'difference'),
                      'current': _joined(current), 'proposed': right,
                      'missing': [symbol for symbol in unlisted(right, symbols) if symbol not in lacked],
                      'change': {'Formula': [right]} if len(current) == 1 else None})
    for identifier, finding in quantities.items():
        right = str(finding.get('right') or '').strip()
        if not right:
            continue
        properties = _answers(items.get(identifier, {})).get('Properties') or []
        swap = _dimension(right, properties) if finding.get('verdict') == 'wrong property' else None
        found.append({'key': f'quantity-{identifier}', 'kind': 'quantity', 'id': identifier,
                      'verdict': finding.get('verdict'), 'page': where.get(identifier), 'place': None,
                      'reason': finding.get('paper'), 'current': None, 'proposed': right, 'missing': [],
                      'change': {'Properties': [swap[1] if value == swap[0] else value for value in properties]}
                      if swap else None})
    return found


def _scaled(items):
    '''The formulas marked dimensional though all their quantities are dimensionless, as suggestions (no model).'''
    found = []
    for identifier in lint.dimensional_by_mistake(items):
        properties = _answers(next(item for item in items if item['id'] == identifier))['Properties']
        found.append({'key': f'property-{identifier}', 'kind': 'property', 'id': identifier,
                      'verdict': 'wrong property', 'page': None, 'place': None, 'reason': None, 'current': None,
                      'proposed': 'is-dimensionless',
                      'missing': [], 'change': {'Properties': [OTHER.get(value, value) for value in properties]}})
    return found


def review(document, claims, transcript, pdf, backend, ledger, model, effort, config, log=print, images_of=None):
    '''What the model finds wrong in *document*, for :func:`applied`; nothing is changed.

    *images_of* gives the images of a page (default: :func:`mardmo_llm.pages.images_of`).

    Returns:
        ``{'removed', 'suggestions', 'passes', 'requests', 'unanswered'}``;
        ``unanswered`` counts the requests whose answer could not be read
        (they count as a pass that found nothing).
    '''
    items = {item['id']: item for item in document.get('items', [])}
    known = set(items) | {quantity['id'] for quantity in _quantities(document['items'])}
    passes, asked = config.review_passes, []

    def ask(requests):
        responses = send_all(backend, requests, config.review_parallel)
        for response in responses:
            ledger.record('review', response.get('usage'), response.get('seconds', 0.0))
        asked.extend(responses)
        return responses

    one = _requests(document, transcript, model, effort, config.max_tokens)
    log(f'review ({passes} × {len(one)} requests)')
    responses, unanswered = ask([request for __ in range(passes) for __, request in one]), 0
    found = {check: [[] for __ in range(passes)] for check in SECTIONS}
    for number, response in enumerate(responses):
        check = one[number % len(one)][0]
        entries = _parsed(response, 'fix' if check == 'delete' else 'checked')
        if entries is None:
            unanswered += 1
            continue
        found[check][number // len(one)] += [
            entry for entry in entries if entry.get('id') in (known if check == 'quantities' else items)
            and (check == 'delete' or entry.get('verdict') not in ('right', None))]
    where = _claimed_pages(claims)
    formulas = {identifier: finding for identifier, finding in _agreed(found['formulas'], passes, 'verdict').items()
                if _answers(items[identifier]).get('Formula')}
    # a misprint is in the paper: another look at its page cannot decide it
    differs = Counter(identifier for findings in found['formulas']
                      for identifier in {entry['id'] for entry in findings if entry['verdict'] != 'misprint'})
    unsure = {identifier: finding for identifier, finding in formulas.items() if differs[identifier] > passes / 2}
    if unsure:
        log(f'review: second look at {len(unsure)} formulas')
        sure = _looks(unsure, items, where, pdf, images_of or pages.images_of, ask, model, effort, config.max_tokens)
        formulas = {identifier: finding for identifier, finding in formulas.items()
                    if identifier not in unsure or identifier in sure}
    result = {
        'removed': _removals(_agreed(found['delete'], passes, 'question'), items, transcript),
        'suggestions': _suggestions(formulas, _agreed(found['quantities'], passes, 'verdict'), items, where)
        + _scaled(document['items']),
        'passes': passes, 'requests': len(asked), 'unanswered': unanswered,
    }
    log(f'review: {len(result["removed"])} items to remove, {len(result["suggestions"])} suggestions')
    return result


# what the user decides

def group_key(removal):
    '''The group of a removal: its question and page.'''
    return f'{removal["question"]}-{removal.get("page") or 0}'


class _Edit:
    '''A copy of a documentation whose items are merged and removed; its rows know where they came from.'''

    def __init__(self, document):
        self.items = {item['id']: copy.deepcopy(item) for item in document['items']}
        self.rows = {}
        for identifier, item in self.items.items():
            for block, rows in (item.get('blocks') or {}).items():
                self.rows[identifier, block] = [((identifier, block, number), row)
                                                for number, row in enumerate(rows, 1)]

    def blocks(self, identifier):
        return {block: rows for (item, block), rows in self.rows.items() if item == identifier}

    def refers(self, identifier):
        '''The items *identifier* refers to, without itself.'''
        rows = [row for rows in self.blocks(identifier).values() for __, row in rows]
        return set(_references([_answers(self.items[identifier]), rows])) - {identifier}

    def merge(self, old, new):
        '''The model *old* becomes *new*: its links go there, and every reference to it.'''
        answers = _answers(self.items[new])
        label = answers.get('Name') or new
        label += f' ({answers["Description"]})' if answers.get('Description') else ''

        def turned(value):
            if isinstance(value, dict):
                if value.get('id') == old:
                    return {**value, 'id': new, **({'text': label} if 'text' in value else {})}
                return {key: turned(entry) for key, entry in value.items()}
            if isinstance(value, list):
                kept = []
                for entry in value:
                    changed = turned(entry)
                    twice = isinstance(changed, dict) and changed.get('id') == new and new in _references(kept)
                    if not twice and (changed == entry or changed not in kept):
                        kept.append(changed)
                return kept
            return new if value == old else value

        for key, value in _answers(self.items[old]).items():        # its tasks and research problems
            if _references(value) and isinstance(value, list):
                there = answers.get(key) or []
                ids = set(_references(there))
                answers[key] = [*there, *(entry for entry in value if not set(_references(entry)) & {*ids, new})]
        for block, rows in self.blocks(old).items():
            there = self.rows.setdefault((new, block), [])
            linked = {reference for __, row in there for reference in _references(row)}
            there += [entry for entry in rows if not set(_references(entry[1])) & {*linked, new}]
            del self.rows[old, block]
        del self.items[old]
        for identifier, item in self.items.items():
            item['answers'] = turned(_answers(item)) if item.get('answers') else item.get('answers')
            for block, rows in self.blocks(identifier).items():
                kept, seen = [], []
                for origin, row in rows:
                    changed = turned(row)
                    if identifier == new and new in _references(changed) and block != 'element':
                        continue                            # it was related to its other form
                    if changed != row and changed in seen:
                        continue
                    seen.append(changed)
                    kept.append((origin, changed))
                self.rows[identifier, block] = kept

    def remove(self, gone):
        '''Take the items *gone* out, with every reference to them.

        A row goes with the last item one of its answers names; only the
        assumption of a relation may be missing.
        '''
        def left(value):
            if isinstance(value, list):
                kept = [entry for entry in value if not (isinstance(entry, dict) and entry.get('id') in gone)
                        and not (isinstance(entry, str) and entry in gone)]
                return kept if kept or not value else None
            named = value.get('id') if isinstance(value, dict) else value
            return None if isinstance(named, str) and named in gone else value

        for identifier in gone:
            for block in self.blocks(identifier):
                del self.rows[identifier, block]
            del self.items[identifier]
        for identifier, item in self.items.items():
            if item.get('answers'):
                item['answers'] = {key: new for key, value in item['answers'].items()
                                   if (new := left(value)) is not None}
            for block, rows in self.blocks(identifier).items():
                kept = []
                for origin, row in rows:
                    new = {key: left(value) for key, value in row.items()}
                    if all(value is not None or row[key] is None or key == 'Assumption' for key, value in new.items()):
                        kept.append((origin, {key: value for key, value in new.items()
                                              if value is not None or row[key] is None}))
                self.rows[identifier, block] = kept

    def result(self, document, claims):
        '''The documentation, and its claims with the rows' new numbers (without those of what is gone).'''
        places, items = {}, []
        for identifier, item in self.items.items():
            blocks = {}
            for block, rows in self.blocks(identifier).items():
                places |= {origin: (identifier, f'{block} #{number}') for number, (origin, __) in enumerate(rows, 1)}
                if rows:
                    blocks[block] = [row for __, row in rows]
            item = {key: value for key, value in item.items() if value is not None}
            if 'blocks' in item:
                item['blocks'] = blocks
            elif blocks:
                item['blocks'] = blocks
            items.append(item)
        kept = []
        for claim in claims:
            match = _ROW.fullmatch(str(claim.get('key') or ''))
            if match:
                place = places.get((claim.get('item'), match[1], int(match[2])))
                if place:
                    kept.append({**claim, 'item': place[0], 'key': place[1]})
            elif claim.get('item') in self.items:
                kept.append(claim)
        return {**document, 'items': items}, kept


def _merges(removals, models):
    '''``{model: the model it becomes}``, through chains; a circle of merges is left out.'''
    into = {removal['id']: removal['into'] for removal in removals
            if removal['question'] == MERGE and removal['into'] in models}
    found = {}
    for old in into:
        new, seen = into[old], {old}
        while new in into and new not in seen:
            seen.add(new)
            new = into[new]
        if new not in seen:
            found[old] = new
    return found


def _uses(edit, identifier):
    '''The quantities in the formula of an item, without itself.'''
    return {reference for __, row in edit.rows.get((identifier, 'element'), ())
            for reference in _references([row.get('Element Quantity')])} - {identifier}


def _without_used(edit, gone):
    '''*gone* without the quantities a formula that stays has a symbol for.'''
    gone = set(gone)
    while True:
        used = {quantity for identifier in edit.items if identifier not in gone for quantity in _uses(edit, identifier)}
        if not used & gone:
            return gone
        kept = {identifier for identifier in used & gone if edit.items[identifier].get('section') == QUANTITY}
        if not kept:
            return gone
        gone -= kept


def _left_alone(edit, gone):
    '''``{item: the item it belonged to}`` of what only the items *gone* referred to: it goes with them.'''
    before = {identifier: edit.refers(identifier) for identifier in edit.items}
    found, everything = {}, set(gone)
    while True:
        needed = set().union(*(refers for identifier, refers in before.items() if identifier not in everything), set())
        new = {}
        for identifier in sorted(everything, key=list(edit.items).index):
            for other in before[identifier]:
                item = edit.items.get(other)
                if item and item.get('section') not in (MODEL, 'Publication') and other not in everything \
                        and other not in needed:
                    new.setdefault(other, identifier)
        if not new:
            return found
        found |= new
        everything |= set(new)


def _name(items, identifier):
    return _answers(items.get(identifier, {})).get('Name') or identifier


def applied(result, decisions=None):
    '''*result* as the user's *decisions* on its review make it (:func:`review`; without one, *result* as it is).

    *decisions* is ``{'restored': [group], 'suggestions': {key: 'accept' or 'reject'}}``.

    Returns:
        A copy of *result* with the changed ``document``, ``claims`` and
        ``unresolved``, and with ``reviewed``: ``groups`` (of what was
        removed, each with ``restored``), ``suggestions`` (of items that
        are left, each with ``decision``), ``hints`` (what the user has to
        change after the import) and ``no_model`` (every model would have
        been removed: nothing was).
    '''
    found, decisions = result.get('review'), decisions or {}
    if not found:
        return result
    restored, decided = set(decisions.get('restored') or ()), decisions.get('suggestions') or {}
    original = {item['id']: item for item in result['document']['items']}
    models = {identifier for identifier, item in original.items() if item.get('section') == MODEL}
    removals = [removal for removal in found.get('removed', []) if removal['id'] in original]
    active = [removal for removal in removals if group_key(removal) not in restored]
    edit, merges = _Edit(result['document']), _merges(active, models)
    gone = {removal['id'] for removal in active if removal['question'] != MERGE}
    merges = {old: new for old, new in merges.items() if old not in gone and new not in gone}
    no_model = bool(models) and models <= gone | set(merges)
    if no_model:
        merges, gone, removals = {}, set(), []
    for old, new in merges.items():
        edit.merge(old, new)
    gone = _without_used(edit, gone)
    along = _left_alone(edit, gone)
    edit.remove(gone | set(along))
    document, claims = edit.result(result['document'], result['claims'])

    suggestions, hints = _decided(found.get('suggestions', []), decided, document, claims, original)
    before = set(lint.errors(result['document'], result['claims']))
    hints += [problem for problem in lint.errors(document, claims) if problem not in before]
    removed = {*gone, *along, *merges}
    unresolved = [problem for problem in result.get('unresolved', [])
                  if not ((match := re.match(r'item (\S+)', str(problem))) and match[1] in removed)]
    return {**result, 'document': document, 'claims': claims, 'unresolved': unresolved, 'reviewed': {
        'groups': _groups(removals, removed, along, original, restored), 'suggestions': suggestions, 'hints': hints,
        'no_model': no_model, 'count': len(removed)}}


def _decided(suggestions, decided, document, claims, original):
    '''Make the accepted changes in *document* and *claims*: ``(suggestions for the page, hints)``.'''
    items = {item['id']: item for item in document['items']}
    named = set(items) | {reference for item in document['items'] for reference in _references(item.get('blocks'))}
    shown, hints = [], []
    for suggestion in suggestions:
        identifier, decision = suggestion['id'], decided.get(suggestion['key'])
        if identifier not in named:
            continue
        name = _name(original, identifier)
        if name == identifier:
            name = next((text for item in original.values() for __, other, text in _elements(item)
                         if other == identifier and text), identifier)
        shown.append({**suggestion, 'name': name, 'decision': decision})
        if decision == REJECT:
            continue
        text = {'name': name, 'text': suggestion['proposed']}
        if decision != ACCEPT:
            hints.append(_('Suggestion of the review, not decided: %(name)s: %(text)s') % text)
        elif suggestion['change'] and identifier in items:
            items[identifier]['answers'] = {**_answers(items[identifier]), **suggestion['change']}
            [key] = suggestion['change']
            reason = f'Corrected in the review of the import: {suggestion["reason"] or suggestion["proposed"]}'
            for number, claim in enumerate(claims):
                if claim.get('item') == identifier and claim.get('key') == key:
                    claims[number] = {**claim, 'basis': 'inferred', 'evidence': None, 'verified': False,
                                      'reason': reason}
            if suggestion['missing']:
                hints.append(_('Add the symbols %(symbols)s to the formula "%(name)s".')
                             % {'symbols': ', '.join(suggestion['missing']), 'name': name})
        else:
            hints.append(_('To change after the import: %(name)s: %(text)s') % text)
    return shown, hints


def _groups(removals, removed, along, original, restored):
    '''The groups of *removals* for the page; an item kept because a formula needs it is not shown.'''
    groups = {}
    for removal in removals:
        key = group_key(removal)
        if key not in restored and removal['id'] not in removed:
            continue
        group = groups.setdefault(key, {'key': key, 'question': removal['question'], 'page': removal.get('page'),
                                        'restored': key in restored, 'entries': [], 'along': []})
        group['entries'].append({**removal, 'name': _name(original, removal['id']),
                                 'section': original[removal['id']].get('section'),
                                 'into_name': _name(original, removal['into']) if removal['into'] else None})
    place = {entry['id']: group for group in groups.values() for entry in group['entries'] if not group['restored']}
    for identifier, owner in along.items():
        group = place.get(owner)
        if group:
            place[identifier] = group
            group['along'].append(_name(original, identifier))
    return sorted(groups.values(), key=lambda group: (QUESTIONS.index(group['question']), group['page'] or 0))
