'''The checks of the guide that MaRDMO's own checks do not make (mardmo_llm.lint), and how the judge asks them.'''
from mardmo_llm import lint
from mardmo_llm.pipeline import _document_problems
from mardmo_llm.tools import Toolbox

from . import fakes

ODE = r'\frac{dN}{dt} = rN\left(1 - \frac{N}{K}\right)'


def doc(*items):
    return {'format': 'mardmo-documentation/1', 'catalog': fakes.CATALOG, 'items': list(items)}


ODE_SYMBOLS = (('N', 'q1'), ('t', 'q4'), ('r', 'q5'), ('K', 'q6'))


def formulation(identifier, formula, symbols=ODE_SYMBOLS):
    rows = [{'Element Symbol': s, 'Element Quantity': {'id': q, 'text': q}} for s, q in symbols]
    return {'id': identifier, 'section': 'Mathematical Formulation',
            'answers': {'Name': identifier, 'Formula': [formula]}, 'blocks': {'element': rows}}


def model(identifier, links=(), relations=(), tasks=()):
    formulations = [{'MM2MF': role, 'MFRelatant': [{'id': f, 'text': f}]} for f, role in links]
    models = [{'IntraClassRelation': relation, 'IntraClassElement': [{'id': other, 'text': other}]}
              for relation, other in relations]
    tasks = {'TRelatant': [{'id': task, 'text': task} for task in tasks]} if tasks else {}
    return {'id': identifier, 'section': 'Mathematical Model', 'answers': {'Name': identifier, **tasks},
            'blocks': {'model-to-formulation': formulations, 'model-to-model': models}}


def quantity(identifier, formula=None, kinds=(), symbols=()):
    answers = {'Name': identifier, **({'Formula': [formula]} if formula else {})}
    blocks = {'element': [{'Element Symbol': s, 'Element Quantity': q} for s, q in symbols],
              'quantity-to-quantity-kind': [{'Q2QK': 'specializes', 'QQKRelatant': [{'id': k, 'text': k}]}
                                            for k in kinds]}
    return {'id': identifier, 'section': 'Quantity', 'answers': answers, 'blocks': blocks}


def test_a_clean_documentation_has_no_findings():
    document = doc(model('m1', [('f1', 'contains-governing-equation')]), formulation('f1', ODE),
                   quantity('q2', r'\sigma \equiv \mu + d', symbols=(('\\sigma', 'q2'), ('\\mu', 'q3'), ('d', 'q7'))),
                   {'id': fakes.TIME, 'section': 'Quantity'})
    assert lint.errors(document) == [] and lint.questions(document) == []


def test_contains_definition_is_an_error_and_assumes_only_on_a_task():
    task = {'id': 't1', 'section': 'Task', 'answers': {'Name': 't1'}, 'blocks': {'task-to-formulation': [
        {'T2MF': 'assumes', 'MFRelatant': [{'id': 'f2', 'text': 'f2'}]}]}}
    document = doc(model('m1', [('f1', 'contains-definition'), ('f2', 'assumes')], tasks=['t1']), task)
    assert lint.errors(document) == [
        'item m1 (Mathematical Model, model-to-formulation #1): the role contains-definition is not used here: a '
        'definition is the defining formula of its quantity (guide, section 3). Remove the link.',
        'item t1 (Task, task-to-formulation #1): the role assumes is not used here: an assumption belongs to the '
        'model the task uses (guide, section 6). Remove the link.']


def test_an_item_related_to_itself_is_an_error():
    assert lint.errors(doc(model('m1', relations=[('specializes', 'm1')]))) == [
        'item m1 (Mathematical Model, model-to-model #1): the item is related to itself. Remove the row.']


def test_the_same_formula_twice_is_an_error_also_with_other_spacing():
    document = doc(model('m1', [('f1', 'contains'), ('f2', 'contains')]), formulation('f1', ODE),
                   formulation('f2', ODE.replace(' ', r'\,')))
    assert lint.errors(document) == [
        'item f2 (Mathematical Formulation): it has the same formula as f1. Keep one of them and change the '
        'references to the other.']


def test_symbols_are_required_and_need_a_quantity_also_given_as_bare_id():
    document = doc(model('m1', [('f1', 'contains'), ('f3', 'contains')]), formulation('f1', ODE, symbols=()),
                   quantity('q2', r'k \equiv p q', symbols=(('k', 'q2'), ('p', ''))),
                   formulation('f3', 'x = y', symbols=(('x', 'q1'),)) | {'blocks': {'element': [
                       {'Element Symbol': 'x', 'Element Quantity': 'q1'}]}})
    assert lint.errors(document) == [
        'item f1 (Mathematical Formulation): its formula has no symbols. List every symbol of the formula with the '
        'quantity it stands for (guide, section 3).',
        "item q2 (Quantity, element #2): the symbol 'p' has no quantity."]


def test_integer_needs_a_stated_claim():
    document = doc(quantity('q1', kinds=[lint.INTEGER]), quantity('q2', kinds=['mardi:Q1', lint.INTEGER]))
    stated = [{'item': 'q2', 'key': 'quantity-to-quantity-kind #2', 'basis': 'stated',
               'evidence': {'page': 1, 'locator': 'Section 2', 'quote': 'n is an integer'}, 'reason': None}]
    assert [error.split(':')[0] for error in lint.errors(document, stated)] == [
        'item q1 (Quantity, quantity-to-quantity-kind #1)']


def test_definitions_with_and_without_equiv_are_questions():
    document = doc(quantity('q1', 'k = p q', symbols=(('k', 'q1'), ('p', 'q2'), ('q', 'q3'))),
                   formulation('f1', r'\sigma \equiv \mu + d',
                               symbols=((r'\sigma', 'q4'), (r'\mu', 'q5'), ('d', 'q6'))))
    assert [question[:60] for question in lint.questions(document)] == [
        'Question: item q1 (Quantity): its defining formula is writte',
        'Question: item f1 (Mathematical Formulation): its formula is']


def test_plain_contains_is_a_question():
    document = doc(model('m1', links=[('f1', 'contains'), ('f2', 'contains-governing-equation')]))
    assert [question.split(':')[1] for question in lint.questions(document)] == [
        ' item m1 (Mathematical Model, model-to-formulation #1)']


def test_a_task_with_an_equation_and_its_own_solution_is_a_question():
    document = doc(model('m1', [('f1', 'contains-governing-equation'), ('f2', 'contains-analytical-solution')]),
                   {'id': 't1', 'section': 'Task', 'answers': {'Name': 't1'}, 'blocks': {'task-to-formulation': [
                       {'T2MF': 'contains-governing-equation', 'MFRelatant': [{'id': 'f1', 'text': 'f1'}]},
                       {'T2MF': 'contains-analytical-solution', 'MFRelatant': [{'id': 'f2', 'text': 'f2'}]}]}})
    assert lint.questions(document) == [
        'Question: item t1 (Task): it links the analytical solution f2 and the equation f1 it solves. A task that '
        'evaluates the solution links the solution only; one that solves the equation numerically links the '
        'equation (guide, section 5).']


def test_a_specialized_model_without_the_conditions_of_the_general_one_is_a_question():
    general = model('m1', [('f1', 'contains-governing-equation'), ('f3', 'contains-constraint-condition'),
                           ('f4', 'contains-initial-condition')], relations=[('specialized-by', 'm3')])
    special = model('m2', [('f2', 'contains-governing-equation'), ('f4', 'contains-initial-condition')],
                    relations=[('specializes', 'm1')])
    third = model('m3', [('f3', 'contains-constraint-condition'), ('f4', 'contains-initial-condition')])
    assert lint.questions(doc(general, special, third)) == [
        'Question: item m2 (Mathematical Model): it does not have the conditions f3 of m1, which it specializes or '
        'approximates. Link those that still hold for it (guide, section 6).']


def test_reused_items_are_not_checked():
    assert lint.errors(doc({'id': 'mardi:Q1', 'section': 'Mathematical Formulation'})) == []


def test_the_judge_asks_a_question_once_and_sends_errors_back_until_corrected():
    toolbox = Toolbox(fakes.Services(), fakes.CATALOG)
    judge = _document_problems(fakes.Services(), fakes.SCHEMA, toolbox, fakes.TRANSCRIPT, fakes.PUBLICATION)
    document = doc(model('m1', [('f1', 'contains-definition')]),
                   quantity('q1', 'k = p q', symbols=(('k', 'q1'), ('p', 'q2'), ('q', 'q3'))),
                   formulation('f1', ODE), {**fakes.document()['items'][-1]})
    first, second = judge({'document': document, 'claims': []}), judge({'document': document, 'claims': []})
    assert [problem[:30] for problem in first] == ['item m1 (Mathematical Model, m', 'Question: item q1 (Quantity): ']
    assert [problem[:30] for problem in second] == ['item m1 (Mathematical Model, m']


# The checks of guide 0.5.1

def _starts(findings, *parts):
    assert len(findings) == len(parts), findings
    for finding, part in zip(findings, parts, strict=True):
        assert part in finding


def test_a_reused_item_is_written_whole_or_as_id_only():
    half = {'id': 'mardi:Q1', 'section': 'Quantity', 'answers': {'Description': 'x'}}
    _starts(lint.errors(doc(half)), 'item mardi:Q1 (Quantity): a reused item is written with its ID and section only')
    assert lint.errors(doc({'id': 'mardi:Q1', 'section': 'Quantity'})) == []
    assert lint.errors(doc({**half, 'answers': {'Name': 'time', 'Description': 'x'}})) == []


def test_one_formula_per_formulation():
    two = formulation('f1', ODE)
    two['answers']['Formula'] = [ODE, 'N(0) = N_0']
    _starts(lint.errors(doc(model('m1', [('f1', 'contains')]), two)), 'it has 2 formulas')


def test_formulas_and_tasks_nothing_leads_to():
    task = {'id': 't1', 'section': 'Task', 'answers': {'Name': 't1'}, 'blocks': {}}
    _starts(lint.errors(doc(formulation('f1', ODE), task)),
            'item f1 (Mathematical Formulation): no model, task or formula leads to it',
            'item t1 (Task): no model has this task')
    assert lint.errors(doc(model('m1', [('f1', 'contains')], tasks=['t1']), formulation('f1', ODE), task)) == []


def test_symbols_missing_in_the_list_and_symbols_not_in_the_formula():
    document = doc(formulation('f1', ODE, symbols=(*ODE_SYMBOLS[:3], ('Z', 'q9'))))
    assert any('K in its formula is not in the list of symbols' in question for question in lint.questions(document))
    assert any('Z' in question for question in lint.questions(document))
    assert not lint.questions(doc(formulation('f1', ODE)))


def test_conditions_belong_to_the_models_with_their_symbols():
    def condition(symbol, quantity):
        return formulation('f2', rf'{symbol} \geq 0', symbols=((symbol, quantity),))
    linked = model('m1', [('f1', 'contains-governing-equation'), ('f2', 'contains-constraint-condition')])
    _starts(lint.questions(doc(linked, formulation('f1', ODE), condition('Z', 'q9'))),
            'item m1 (Mathematical Model): no quantity of its conditions f2 occurs in its equations')
    assert lint.questions(doc(linked, formulation('f1', ODE), condition('K', 'q6'))) == []


def test_an_inequality_is_no_governing_equation():
    limit = formulation('f1', r'N \leq K', symbols=(('N', 'q1'), ('K', 'q6')))
    _starts(lint.questions(doc(model('m1', [('f1', 'contains-governing-equation')]), limit)), 'it is an inequality')
    assert lint.questions(doc(model('m1', [('f1', 'contains-constraint-condition')]), limit)) == []


def test_a_form_put_into_the_equation_is_not_contained_in_it():
    rows = [{'IntraClassRelation': 'contains', 'IntraClassElement': [{'id': 'f2'}]},
            {'IntraClassRelation': 'specializes', 'IntraClassElement': [{'id': 'f3'}], 'Assumption': [{'id': 'f2'}]}]
    equation = formulation('f1', ODE)
    equation['blocks']['formulation-to-formulation'] = rows
    _starts(lint.questions(doc(equation)), 'it contains f2 and has it as the assumption')
    equation['blocks']['formulation-to-formulation'] = rows[1:]
    assert lint.questions(doc(equation)) == []


def test_an_initial_condition_is_a_formulation_of_its_own():
    _starts(lint.questions(doc(formulation('f1', ODE + r', \quad N(0) = N_0'))),
            'its formula has an equation and its initial condition')


def test_the_properties_fit_the_quantities():
    noise = quantity('q1')
    noise['answers']['Properties'] = ['is-stochastic']
    equation = formulation('f1', ODE)
    equation['answers']['Properties'] = ['is-deterministic']
    _starts(lint.questions(doc(noise, equation)), 'it is deterministic, but q1 in it is stochastic (guide, section 3)')


def test_a_dimensional_formula_has_a_dimensional_quantity():
    equation = formulation('f1', ODE, (('N', 'q1'), ('K', 'q2')))
    equation['answers']['Properties'] = ['is-dimensional']
    first, second = quantity('q1'), quantity('q2')
    first['answers']['Properties'] = ['is-dimensionless']
    told = 'it is dimensional, but all its quantities are dimensionless'
    assert not any(told in finding for finding in lint.questions(doc(first, second, equation)))
    second['answers']['Properties'] = ['is-dimensionless']
    assert any(told in finding for finding in lint.questions(doc(first, second, equation)))


def test_an_item_that_is_a_solution_is_no_quantity():
    stress = quantity('q1')
    stress['blocks']['quantity-to-quantity'] = [
        {'Q2Q': 'specializes', 'QQRelatant': [
            {'id': 'mardi:Q1', 'text': 'shear stress (analytic solution for the shear stress)'}]},
        {'Q2Q': 'specializes', 'QQRelatant': [{'id': 'mardi:Q2', 'text': 'shear stress (force per area)'}]}]
    told = [finding for finding in lint.questions(doc(stress)) if 'is a formula or a solution by its' in finding]
    assert len(told) == 1 and 'mardi:Q1' in told[0]


def test_a_formula_that_states_nothing():
    symbols = (('N', 'q1'), ('K', 'q6'))
    _starts(lint.questions(doc(formulation('f1', r'\frac{N}{K}', symbols=symbols))),
            'its formula is only an expression')
    for statement in (r'N \ll K', 'N = K', r'N \xrightarrow{} K', r'N \to K', r'N \text{ is smaller than } K'):
        assert lint.questions(doc(formulation('f1', statement, symbols=symbols))) == [], statement
