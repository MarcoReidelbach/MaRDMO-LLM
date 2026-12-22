'''Checks of the annotation guide that MaRDMO's own checks do not make.

The judge of the relate pass (:func:`mardmo_llm.pipeline._document_problems`)
sends their findings back with MaRDMO's problems.  :func:`errors` are rules
of the guide that a documentation breaks; they come back until they are
corrected.  :func:`questions` are signs of a mistake that may still be right;
each comes back once (``Question: …``), and an item left as it is counts as
answered.

Both read the document as the model writes it: items with ``id``,
``section``, ``answers`` and ``blocks``; reused items of the MaRDI Portal or
Wikidata carry only ``id`` and ``section`` and are not checked.
'''
import re

MODEL, FORMULATION, QUANTITY, TASK = 'Mathematical Model', 'Mathematical Formulation', 'Quantity', 'Task'
INTEGER = 'mardi:Q6673724'
#: Roles between a model or task and a formulation that the guide does not use (sections 3 and 6), by block.
FORBIDDEN_ROLES = {
    'model-to-formulation': {
        'contains-definition': 'a definition is the defining formula of its quantity (guide, section 3)',
    },
    'task-to-formulation': {
        'contains-definition': 'a definition is the defining formula of its quantity (guide, section 3)',
        'assumes': 'an assumption belongs to the model the task uses (guide, section 6)',
    },
}
CONDITIONS = ('contains-initial-condition', 'contains-boundary-condition', 'contains-constraint-condition')
_SPACES = re.compile(r'\s+|\\[,;:! ]|\\q?quad\b')


def _own(item):
    '''Whether *item* is written here (not a reused item with ID and section only).'''
    return bool(item.get('answers') or item.get('blocks'))


def _rows(item, block):
    return (item.get('blocks') or {}).get(block) or []


def _ids(value):
    '''The item IDs in a relatant answer: a list of ``{id, text}``, a single ``{id, text}`` or a bare ID.'''
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, dict):
        return [value['id']] if value.get('id') else []
    if isinstance(value, list):
        return [identifier for entry in value for identifier in _ids(entry)]
    return []


def _where(item, block=None, number=None):
    field = f', {block} #{number}' if block else ''
    return f'item {item.get("id")} ({item.get("section")}{field})'


def _formulas(item):
    return [formula for formula in (item.get('answers') or {}).get('Formula') or [] if formula]


def _roles(item, block, key):
    '''``{formulation ID: role}`` of a model's or task's links to formulations.'''
    found = {}
    for row in _rows(item, block):
        for identifier in _ids(row.get('MFRelatant')):
            found[identifier] = row.get(key)
    return found


def _forbidden_roles(items):
    for item in items:
        for block, key in (('model-to-formulation', 'MM2MF'), ('task-to-formulation', 'T2MF')):
            for number, row in enumerate(_rows(item, block), 1):
                role = row.get(key)
                if role in FORBIDDEN_ROLES[block]:
                    yield (f'{_where(item, block, number)}: the role {role} is not used here: '
                           f'{FORBIDDEN_ROLES[block][role]}. Remove the link.')


def _self_relations(items):
    for item in items:
        for block, rows in (item.get('blocks') or {}).items():
            if block == 'element':  # the symbol of a quantity's own defining formula stands for the quantity
                continue
            for number, row in enumerate(rows, 1):
                for key, value in row.items():
                    if key != 'Assumption' and item.get('id') in _ids(value):
                        yield f'{_where(item, block, number)}: the item is related to itself. Remove the row.'


def _duplicate_formulas(items):
    seen = {}
    for item in items:
        if item.get('section') != FORMULATION:
            continue
        for formula in _formulas(item):
            key = _SPACES.sub('', formula)
            if key in seen and seen[key] != item.get('id'):
                yield (f'item {item.get("id")} ({FORMULATION}): it has the same formula as {seen[key]}. Keep one of '
                       'them and change the references to the other.')
            seen.setdefault(key, item.get('id'))


def _symbols(items):
    for item in items:
        if item.get('section') not in (FORMULATION, QUANTITY) or not _formulas(item):
            continue
        rows = _rows(item, 'element')
        if not rows:
            yield (f'{_where(item)}: its formula has no symbols. List every symbol of the formula with the quantity '
                   'it stands for (guide, section 3).')
        for number, row in enumerate(rows, 1):
            if not _ids(row.get('Element Quantity')):
                yield f'{_where(item, "element", number)}: the symbol {row.get("Element Symbol")!r} has no quantity.'


def _integers(items, claims):
    stated = {(claim.get('item'), claim.get('key')) for claim in claims
              if claim.get('basis') == 'stated' and claim.get('evidence')}
    for item in items:
        if item.get('section') != QUANTITY:
            continue
        for number, row in enumerate(_rows(item, 'quantity-to-quantity-kind'), 1):
            key = f'quantity-to-quantity-kind #{number}'
            if INTEGER in _ids(row.get('QQKRelatant')) and (item.get('id'), key) not in stated:
                yield (f'{_where(item, "quantity-to-quantity-kind", number)}: only a quantity the paper declares to '
                       'take whole-number values is related to "integer", with a stated claim that quotes the '
                       'declaration (guide, section 3). A count in a differential equation is not: remove the row, '
                       'or give the quote.')


def errors(document, claims=()):
    '''What breaks a rule of the guide, as sentences for the repair round (*claims*: for the integer check).'''
    items = [item for item in document.get('items') or [] if _own(item)]
    return [*_forbidden_roles(items), *_self_relations(items), *_duplicate_formulas(items), *_symbols(items),
            *_integers(items, claims)]


def _definitions(items):
    for item in items:
        formulas = _formulas(item)
        if item.get('section') == QUANTITY and formulas and not any(r'\equiv' in f for f in formulas):
            yield (f'Question: {_where(item)}: its defining formula is written without \\equiv. If it only defines '
                   'the quantity, write it with \\equiv; if it is an equation of the model, it is a formulation of '
                   'the model, not the formula of the quantity.')
        if item.get('section') == FORMULATION and any(r'\equiv' in f for f in formulas):
            yield (f'Question: {_where(item)}: its formula is written with \\equiv. If it only defines a quantity, it '
                   'is the defining formula of that quantity (guide, section 3), not a formulation.')


def _plain_contains(items):
    for item in items:
        for block, key in (('model-to-formulation', 'MM2MF'), ('task-to-formulation', 'T2MF')):
            for number, row in enumerate(_rows(item, block), 1):
                if row.get(key) == 'contains':
                    yield (f'Question: {_where(item, block, number)}: the formula is linked with plain contains. Give '
                           'the role it has (governing equation, a condition, analytical solution, ...); keep plain '
                           'contains only where no role fits (guide, section 6).')


def _solution_and_equation(items):
    solved = {}
    for item in items:
        if item.get('section') == MODEL:
            roles = _roles(item, 'model-to-formulation', 'MM2MF')
            equations = {f for f, role in roles.items() if role == 'contains-governing-equation'}
            for formula, role in roles.items():
                if role == 'contains-analytical-solution':
                    solved[formula] = equations
    for item in items:
        if item.get('section') != TASK:
            continue
        roles = _roles(item, 'task-to-formulation', 'T2MF')
        for formula, role in roles.items():
            both = [f for f in solved.get(formula, ()) if roles.get(f) == 'contains-governing-equation']
            if role == 'contains-analytical-solution' and both:
                yield (f'Question: {_where(item)}: it links the analytical solution {formula} and the equation '
                       f'{", ".join(both)} it solves. A task that evaluates the solution links the solution only; '
                       'one that solves the equation numerically links the equation (guide, section 5).')


def _inherited_conditions(items):
    by_id = {item.get('id'): item for item in items}
    pairs = []
    for item in items:
        if item.get('section') != MODEL:
            continue
        for row in _rows(item, 'model-to-model'):
            relation = row.get('IntraClassRelation')
            for other in _ids(row.get('IntraClassElement')):
                if relation in ('specializes', 'approximates'):
                    pairs.append((other, item.get('id')))
                elif relation in ('specialized-by', 'approximated-by'):
                    pairs.append((item.get('id'), other))
    for general, special in dict.fromkeys(pairs):
        if general not in by_id or special not in by_id:
            continue
        conditions = {f for f, role in _roles(by_id[general], 'model-to-formulation', 'MM2MF').items()
                      if role in CONDITIONS}
        missing = sorted(conditions - set(_roles(by_id[special], 'model-to-formulation', 'MM2MF')))
        if missing:
            yield (f'Question: item {special} ({MODEL}): it does not have the conditions {", ".join(missing)} of '
                   f'{general}, which it specializes or approximates. Link those that still hold for it (guide, '
                   'section 6).')


def questions(document):
    '''What may be a mistake, as questions for one repair round.'''
    items = [item for item in document.get('items') or [] if _own(item)]
    return [*_definitions(items), *_plain_contains(items), *_solution_and_equation(items),
            *_inherited_conditions(items)]
