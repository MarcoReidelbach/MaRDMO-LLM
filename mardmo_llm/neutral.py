'''Content of a paper that its ground truth leaves out: set aside before scoring.

A ground truth documents what its author chose to document, not always
all of the paper (the models a review only lists, for example).  A
neutral list (``<paper>.json``, the names of such models) says what an
extraction may document without gain or loss:

    {"why": "the review lists them, the truth documents only ...",
     "models": ["hyperbolic growth model", "Schnute growth model"]}

:func:`set_aside` takes these models out of an extraction before it is
scored, with every item only they reach (their formulations, the
assumptions of their relations, quantities of no other item) and every
reference to them.  MaRDMO's scorer counts every model as required, so
adding them to the truth as optional items is no way.
'''
import json
import re
from copy import deepcopy
from pathlib import Path

ROOTS = ('Publication', 'Mathematical Model')


def _plain(text):
    return ' '.join(re.sub(r'[^\w\s]', ' ', (text or '').lower()).split())


def load(neutral_dir, paper):
    '''The neutral list of *paper* in *neutral_dir*, or None (no directory or no list).'''
    if neutral_dir is None:
        return None
    path = Path(neutral_dir) / f'{paper}.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def _references(value):
    '''The IDs that *value* (answers or blocks of an item) refers to: every ``{"id": ...}``.'''
    if isinstance(value, dict):
        found = [value['id']] if isinstance(value.get('id'), str) else []
        return found + [ref for key, entry in value.items() if key != 'id' for ref in _references(entry)]
    if isinstance(value, list):
        return [ref for entry in value for ref in _references(entry)]
    return []


def _reach(items, start, barrier, cut=False):
    '''The IDs reached from *start* by references, without passing *barrier*.

    With *cut*, a row of a block that refers to *barrier* is not followed
    at all: it goes with the item it refers to (the assumption of a
    relation to a neutral model, for example).
    '''
    seen, todo = set(start), list(start)
    while todo:
        item = items.get(todo.pop())
        if item is None:
            continue
        rows = [row for rows in (item.get('blocks') or {}).values() for row in rows or []]
        if cut:
            rows = [row for row in rows if not set(_references(row)) & barrier]
        for ref in _references([item.get('answers'), rows]):
            if ref in items and ref not in seen and ref not in barrier:
                seen.add(ref)
                todo.append(ref)
    return seen


def _kept_refs(entry, removed):
    '''*entry* (one reference or a list of them) without the references to *removed*; None if none is left.'''
    if isinstance(entry, list):
        kept = [single for single in entry if not (isinstance(single, dict) and single.get('id') in removed)]
        return kept if kept or not entry else None
    if isinstance(entry, dict) and entry.get('id') in removed:
        return None
    return entry


def _without(item, removed):
    '''*item* without its references to *removed*.

    An answer without references left goes; a row of a block goes as soon
    as one of its fields has lost all of its references.
    '''
    answers = {}
    for key, entry in (item.get('answers') or {}).items():
        entry = _kept_refs(entry, removed)
        if entry is not None:
            answers[key] = entry
    blocks = {}
    for name, rows in (item.get('blocks') or {}).items():
        kept = []
        for row in rows or []:
            new = {key: _kept_refs(entry, removed) for key, entry in (row or {}).items()}
            if all(entry is not None for entry in new.values()):
                kept.append(new)
        if kept:
            blocks[name] = kept
    new = dict(item)
    for key, value in (('answers', answers), ('blocks', blocks)):
        if value or key in item:
            new[key] = value
    return new


def set_aside(document, neutral):
    '''*document* without the models of the list *neutral* and what only they reach.

    Returns:
        ``(document, removed)``: a copy, and the IDs taken out, sorted.
        Without list (None) or matching model, the document as it is and ``[]``.
    '''
    names = {_plain(name) for name in (neutral or {}).get('models', [])}
    items = {item['id']: item for item in document.get('items', []) if item.get('id')}
    roots = {identifier for identifier, item in items.items() if item.get('section') == 'Mathematical Model'
             and _plain((item.get('answers') or {}).get('Name')) in names}
    if not roots:
        return document, []
    others = {identifier for identifier, item in items.items() if item.get('section') in ROOTS} - roots
    kept = _reach(items, others, roots, cut=True)
    # What the rows to the neutral models in kept items refer to goes with them, unless kept otherwise
    cut = {ref for identifier in kept for rows in (items[identifier].get('blocks') or {}).values()
           for row in rows or [] if set(_references(row)) & roots for ref in _references(row)}
    removed = _reach(items, roots | (cut - kept), kept) - kept
    result = deepcopy(document)
    result['items'] = [_without(item, removed) for item in result['items'] if item.get('id') not in removed]
    return result, sorted(removed)
