'''Short refs for the model's own items, in place of ``user:`` IDs.

An item of the user's own has a ``user:<uuid>`` ID in MaRDMO, given when it
is saved.  The model gives its new items short refs (``m1``, ``f1``,
``q1``, …), as the prompts ask; MaRDMO gives each of them a fresh
``user:`` ID on import.  An ID the model makes up as ``user:…`` would be
taken as that item's identity: two imports with the same made-up ID would
be one item.  :func:`own_refs` turns every ``user:`` ID of a documentation
into a short ref, with the references to it and its claims; the worked
example goes through it too, so that it shows refs, as the prompts ask.
'''
import re

USER_PREFIX = 'user:'
REF = re.compile(r'^[a-z]+\d+$')
SKIPPED_WORDS = {'mathematical'}


def section_prefix(section):
    '''The letters of a ref for an item of *section*: ``Research Problem`` -> ``rp``, ``Quantity`` -> ``q``.'''
    words = [word for word in re.findall(r'[A-Za-z]+', section or '') if word.lower() not in SKIPPED_WORDS]
    return ''.join(word[0].lower() for word in words) or 'i'


def ref_map(items):
    '''``{user: ID: short ref}`` for the ``user:`` IDs of *items*, in their order.

    ``user:m1`` becomes ``m1`` where no other item has that ID; any other
    ``user:`` ID (a UUID, made up or not) becomes the next free ref of its
    section (``q1``, ``q2``, …).
    '''
    taken = {item.get('id') for item in items if isinstance(item, dict)}
    mapping = {}
    for item in items:
        identifier = item.get('id') if isinstance(item, dict) else None
        if not isinstance(identifier, str) or not identifier.startswith(USER_PREFIX) or identifier in mapping:
            continue
        rest = identifier[len(USER_PREFIX):]
        if REF.match(rest) and rest not in taken:
            ref = rest
        else:
            prefix, number = section_prefix(item.get('section')), 1
            while f'{prefix}{number}' in taken:
                number += 1
            ref = f'{prefix}{number}'
        taken.add(ref)
        mapping[identifier] = ref
    return mapping


def with_ids(value, mapping):
    '''*value* (a part of a documentation) with the IDs of *mapping* replaced, wherever they stand.'''
    if isinstance(value, dict):
        return {key: with_ids(item, mapping) for key, item in value.items()}
    if isinstance(value, list):
        return [with_ids(item, mapping) for item in value]
    if isinstance(value, str):
        return mapping.get(value, value)
    return value


def own_refs(document, claims=None):
    '''*document* and *claims* with short refs in place of ``user:`` IDs: ``(document, claims)``.

    The items' IDs, every reference in answers and blocks and the
    ``item`` of every claim are renamed; nothing else changes.  Without
    ``user:`` IDs both come back as they are.
    '''
    claims = list(claims or [])
    items = (document or {}).get('items') or []
    mapping = ref_map(items)
    if not mapping:
        return document, claims
    renamed = [{**item, **{key: with_ids(item[key], mapping) for key in ('id', 'answers', 'blocks') if key in item}}
               if isinstance(item, dict) else item for item in items]
    claims = [{**claim, 'item': mapping.get(claim.get('item'), claim.get('item'))} if isinstance(claim, dict)
              else claim for claim in claims]
    return {**document, 'items': renamed}, claims
