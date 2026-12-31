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

from .symbols import base, bound, different, foreign, unlisted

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
PORTAL = ('mardi:', 'wikidata:')
_INEQUALITY = re.compile(r'\\(?:leqslant|geqslant|leq|geq|le|ge)(?![a-zA-Z])|[<>]')
#: What makes a formula a statement: a relation, a membership, a mapping, a reaction, or words ("f is concave").
_STATEMENT = re.compile(r'[=<>≤≥≡≈∈→]|\\(?:n?eq|equiv|n?leq?|n?geq?|[lg]eqslant|ll|gg|[lg]esssim|gtrsim|approx'
                        r'|sim(?:eq)?|cong|propto|ne|in|notin|ni|(?:sub|sup)set(?:eq)?|perp|parallel|to|mapsto|gets|iff'
                        r'|implies|triangleq|coloneqq|[a-zA-Z]*(?:arrow|harpoonup|harpoons)|text)(?![a-zA-Z])')
_TIME_DERIVATIVE = re.compile(r'\\d?frac\s*\{\s*(?:\\mathrm\s*\{\s*d\s*\}|d|\\partial)\s*([^{}]*?)\}'
                              r'|\\dot\s*\{?\s*(\\?[a-zA-Z]+)')
_AT_START = re.compile(r'(\\?[a-zA-Z]+)(?:_\{?\w+\}?)?\s*\((?:0|0\s*,\s*[a-z]|[a-z]\s*,\s*0)\)\s*&?\s*=')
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


def _without_name(document):
    for item in document.get('items') or []:
        if _own(item) and str(item.get('id')).startswith(PORTAL) and item.get('section') != 'Publication' \
                and not (item.get('answers') or {}).get('Name'):
            yield (f'{_where(item)}: a reused item is written with its ID and section only, or whole: this one has '
                   'some answers or blocks but no name (guide, section 2).')


def _several_formulas(items):
    for item in items:
        if item.get('section') == FORMULATION and len(_formulas(item)) > 1 \
                and not str(item.get('id')).startswith(PORTAL):
            yield (f'{_where(item)}: it has {len(_formulas(item))} formulas. One formula per formulation: write a '
                   'formulation for each, or one block if the paper treats them as one system (guide, section 3).')


def _unlinked(items):
    '''Formulations and tasks nothing leads to: no model, task, formulation or relation.'''
    formulas, tasks = set(), set()
    for item in items:
        for task in _ids((item.get('answers') or {}).get('TRelatant')):
            tasks.add(task)
        for block, key in (('model-to-formulation', 'MFRelatant'), ('task-to-formulation', 'MFRelatant'),
                           ('formulation-to-formulation', 'IntraClassElement'),
                           ('formulation-to-formulation', 'Assumption'), ('model-to-model', 'Assumption')):
            for row in _rows(item, block):
                formulas.update(_ids(row.get(key)))
    for item in items:
        if item.get('section') == FORMULATION and item.get('id') not in formulas:
            yield (f'{_where(item)}: no model, task or formula leads to it. Link it to the model it belongs to, or '
                   'remove it (guide, section 6).')
        if item.get('section') == TASK and item.get('id') not in tasks:
            yield f'{_where(item)}: no model has this task. Link it from the model it computes (guide, section 6).'


def errors(document, claims=()):
    '''What breaks a rule of the guide, as sentences for the repair round (*claims*: for the integer check).'''
    items = [item for item in document.get('items') or [] if _own(item)]
    return [*_forbidden_roles(items), *_self_relations(items), *_duplicate_formulas(items), *_symbols(items),
            *_integers(items, claims), *_without_name(document), *_several_formulas(items), *_unlinked(items)]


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


def _elements(item):
    '''``[(symbol, quantity ID)]`` of a formula's symbols.'''
    return [(row.get('Element Symbol') or '', identifier) for row in _rows(item, 'element')
            for identifier in _ids(row.get('Element Quantity'))[:1]]


def _symbol_lists(items):
    for item in items:
        formula, elements = ' '.join(_formulas(item)), _elements(item)
        if item.get('section') not in (FORMULATION, QUANTITY) or not formula or not elements:
            continue
        symbols = [symbol for symbol, _ in elements]
        missing = unlisted(formula, symbols)
        if missing:
            yield (f'Question: {_where(item)}: {", ".join(missing)} in its formula is not in the list of symbols. Add '
                   'what stands for a quantity (also time, position and the domain of an integral); running indices, '
                   'standard functions, operators and number sets stay out (guide, section 3).')
        extra = foreign(formula, symbols)
        if extra:
            yield (f'Question: {_where(item)}: the symbols {", ".join(extra)} are listed but not in its formula. '
                   'Remove them, or correct the formula (guide, section 3).')
        integrated, symbols_of = bound(formula), {}
        for symbol, identifier in elements:
            if not base(symbol) & integrated:
                symbols_of.setdefault(identifier, []).append(symbol)
        for identifier, own in symbols_of.items():
            if len(different(own)) > 1:
                yield (f'Question: {_where(item)}: the symbols {", ".join(different(own))} stand for the same quantity '
                       f'{identifier}. Different symbols are different quantities (guide, section 3).')


def _properties(item):
    return set((item.get('answers') or {}).get('Properties') or [])


def dimensional_by_mistake(items):
    '''The IDs of the formulations marked dimensional whose quantities are all here and all dimensionless.'''
    by_id, found = {item.get('id'): item for item in items}, []
    for item in items:
        identifiers = {identifier for _, identifier in _elements(item)}
        if item.get('section') == FORMULATION and identifiers and 'is-dimensional' in _properties(item) \
                and all('is-dimensionless' in _properties(by_id.get(identifier, {})) for identifier in identifiers):
            found.append(item.get('id'))
    return found


def _formula_properties(items):
    by_id = {item.get('id'): item for item in items}
    mistaken = set(dimensional_by_mistake(items))
    for item in items:
        if item.get('section') != FORMULATION or not _elements(item):
            continue
        quantities = [by_id[i] for i in sorted({identifier for _, identifier in _elements(item)}) if i in by_id]
        if item.get('id') in mistaken:
            yield (f'Question: {_where(item)}: it is dimensional, but all its quantities are dimensionless. Correct '
                   'the formula or the quantities (guide, section 3).')
        random = [quantity['id'] for quantity in quantities if 'is-stochastic' in _properties(quantity)]
        if 'is-deterministic' in _properties(item) and random:
            yield (f'Question: {_where(item)}: it is deterministic, but {", ".join(random)} in it is stochastic '
                   '(guide, section 3).')


#: The text of a reference to an item that is a formula or a solution, not a quantity ("shear stress (analytic
#: solution for the shear stress)").
_FORMULA_ITEM = re.compile(r'\((?:the |an? )?(?:(?:analytic|analytical|exact|numerical) )?(?:solution|equation|formula'
                           r'|formulation)\b', re.IGNORECASE)


def _formulas_as_quantities(items):
    '''Quantities related to an item that is a formula or a solution by its description.'''
    blocks = (('quantity-to-quantity', 'QQRelatant'), ('quantity-to-quantity-kind', 'QQKRelatant'),
              ('quantity-kind-to-quantity', 'QKQRelatant'), ('element', 'Element Quantity'))
    for item in items:
        for block, key in blocks:
            for number, row in enumerate(_rows(item, block), 1):
                entries = row.get(key) if isinstance(row.get(key), list) else [row.get(key)]
                for entry in entries:
                    if isinstance(entry, dict) and _FORMULA_ITEM.search(entry.get('text') or ''):
                        yield (f'Question: {_where(item, block, number)}: {entry.get("id")} ("{entry["text"]}") is a '
                               'formula or a solution by its description, not a quantity. Relate the quantity to the '
                               'quantity it is, or remove the row (guide, section 4).')


def _reach(start, parts):
    '''The formulations *start* and what they contain, and so on.'''
    found, waiting = set(), list(start)
    while waiting:
        formula = waiting.pop()
        if formula not in found:
            found.add(formula)
            waiting += parts.get(formula, ())
    return found


def _foreign_conditions(items):
    '''Conditions linked to a model none of whose equations has a quantity of theirs.'''
    by_id = {item.get('id'): item for item in items}
    parts = {item.get('id'): {other for row in _rows(item, 'formulation-to-formulation')
                              if row.get('IntraClassRelation') == 'contains'
                              for other in _ids(row.get('IntraClassElement'))} for item in items}
    quantities = {item.get('id'): {identifier for _, identifier in _elements(item)} for item in items}
    for item in items:
        if item.get('section') != MODEL:
            continue
        roles = _roles(item, 'model-to-formulation', 'MM2MF')
        equations = _reach((f for f, role in roles.items() if role not in (*CONDITIONS, 'assumes')), parts)
        if not equations or not equations <= set(by_id):        # a reused formula: its symbols are not known here
            continue
        known = set().union(*(quantities[formula] for formula in equations))
        conditions = {f: quantities[f] for f, role in roles.items() if role in CONDITIONS and quantities.get(f)}
        size = -1
        while size != len(known):                               # through definitions, and data of joined conditions
            size = len(known)
            known |= {other for identifier in known for other in quantities.get(identifier, ())}
            known |= {other for formula, own in conditions.items() if own & known
                      and roles[formula] != 'contains-constraint-condition' for other in own}
        far = sorted(formula for formula, own in conditions.items() if not own & known)
        if far:
            yield (f'Question: {_where(item)}: no quantity of its conditions {", ".join(far)} occurs in its equations. '
                   'A condition is linked only to the models whose formulas have its symbols (guide, section 6).')


def _constraints_as_equations(items):
    blocks = (('model-to-formulation', 'MM2MF'), ('task-to-formulation', 'T2MF'))
    equations = {f for item in items for block, key in blocks
                 for f, role in _roles(item, block, key).items() if role == 'contains-governing-equation'}
    for item in items:
        text = ' '.join(_formulas(item))
        if item.get('id') in equations and item.get('section') == FORMULATION and '=' not in text \
                and _INEQUALITY.search(text):
            yield (f'Question: {_where(item)}: it is an inequality, but linked as governing equation. A limit or '
                   'condition is linked as constraint condition, from the model and from its tasks (guide, section 6).')


def _expressions(items):
    '''Formulations whose formula states nothing: an expression such as U/N.'''
    for item in items:
        text = ' '.join(_formulas(item))
        if item.get('section') == FORMULATION and text and not _STATEMENT.search(text):
            yield (f'Question: {_where(item)}: its formula is only an expression, it states nothing. Write the formula '
                   'of the paper; if the paper says it only in words, remove the item and say it in the long '
                   'description of the model (guide, section 1).')


def _form_twice(items):
    for item in items:
        rows = _rows(item, 'formulation-to-formulation')
        contained = {f for row in rows if row.get('IntraClassRelation') == 'contains'
                     for f in _ids(row.get('IntraClassElement'))}
        both = sorted({f for row in rows if row.get('IntraClassRelation') == 'specializes'
                       for f in _ids(row.get('Assumption'))} & contained)
        if both:
            yield (f'Question: {_where(item)}: it contains {", ".join(both)} and has it as the assumption of a '
                   'specialization. Where the form is put into the equation, it does not contain it (guide, section '
                   '6).')


def _start_in_block(items):
    for item in items:
        text = ' '.join(_formulas(item))
        if item.get('section') != FORMULATION or not _TIME_DERIVATIVE.search(text):
            continue
        changing = {name for found in _TIME_DERIVATIVE.findall(text) for name in base(' '.join(found))}
        if any(base(symbol) & changing for symbol in _AT_START.findall(text)):
            yield (f'Question: {_where(item)}: its formula has an equation and its initial condition. The initial '
                   'condition is a formulation of its own (guide, section 1).')


def questions(document):
    '''What may be a mistake, as questions for one repair round.'''
    items = [item for item in document.get('items') or [] if _own(item)]
    return [*_definitions(items), *_plain_contains(items), *_solution_and_equation(items),
            *_inherited_conditions(items), *_symbol_lists(items), *_formula_properties(items),
            *_formulas_as_quantities(items),
            *_foreign_conditions(items), *_constraints_as_equations(items), *_form_twice(items), *_expressions(items),
            *_start_in_block(items)]
