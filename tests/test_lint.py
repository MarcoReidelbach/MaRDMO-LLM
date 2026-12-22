'''The checks of the guide that MaRDMO's own checks do not make (mardmo_llm.lint), and how the judge asks them.'''
from mardmo_llm import lint
from mardmo_llm.pipeline import _document_problems
from mardmo_llm.tools import Toolbox

from . import fakes

ODE = r'\frac{dN}{dt} = rN\left(1 - \frac{N}{K}\right)'


def doc(*items):
    return {'format': 'mardmo-documentation/1', 'catalog': fakes.CATALOG, 'items': list(items)}


def formulation(identifier, formula, symbols=(('N', 'q1'),)):
    rows = [{'Element Symbol': s, 'Element Quantity': {'id': q, 'text': q}} for s, q in symbols]
    return {'id': identifier, 'section': 'Mathematical Formulation',
            'answers': {'Name': identifier, 'Formula': [formula]}, 'blocks': {'element': rows}}


def model(identifier, links=(), relations=()):
    formulations = [{'MM2MF': role, 'MFRelatant': [{'id': f, 'text': f}]} for f, role in links]
    models = [{'IntraClassRelation': relation, 'IntraClassElement': [{'id': other, 'text': other}]}
              for relation, other in relations]
    return {'id': identifier, 'section': 'Mathematical Model', 'answers': {'Name': identifier},
            'blocks': {'model-to-formulation': formulations, 'model-to-model': models}}


def quantity(identifier, formula=None, kinds=(), symbols=()):
    answers = {'Name': identifier, **({'Formula': [formula]} if formula else {})}
    blocks = {'element': [{'Element Symbol': s, 'Element Quantity': q} for s, q in symbols],
              'quantity-to-quantity-kind': [{'Q2QK': 'specializes', 'QQKRelatant': [{'id': k, 'text': k}]}
                                            for k in kinds]}
    return {'id': identifier, 'section': 'Quantity', 'answers': answers, 'blocks': blocks}


def test_a_clean_documentation_has_no_findings():
    document = doc(model('m1', [('f1', 'contains-governing-equation')]), formulation('f1', ODE),
                   quantity('q2', r'\sigma \equiv \mu + d', symbols=(('\\sigma', 'q2'), ('\\mu', 'q3'))),
                   {'id': fakes.TIME, 'section': 'Quantity'})
    assert lint.errors(document) == [] and lint.questions(document) == []


def test_contains_definition_is_an_error_and_assumes_only_on_a_task():
    task = {'id': 't1', 'section': 'Task', 'answers': {'Name': 't1'}, 'blocks': {'task-to-formulation': [
        {'T2MF': 'assumes', 'MFRelatant': [{'id': 'f2', 'text': 'f2'}]}]}}
    document = doc(model('m1', [('f1', 'contains-definition'), ('f2', 'assumes')]), task)
    assert lint.errors(document) == [
        'item m1 (Mathematical Model, model-to-formulation #1): the role contains-definition is not used here: a '
        'definition is the defining formula of its quantity (guide, section 3). Remove the link.',
        'item t1 (Task, task-to-formulation #1): the role assumes is not used here: an assumption belongs to the '
        'model the task uses (guide, section 6). Remove the link.']


def test_an_item_related_to_itself_is_an_error():
    assert lint.errors(doc(model('m1', relations=[('specializes', 'm1')]))) == [
        'item m1 (Mathematical Model, model-to-model #1): the item is related to itself. Remove the row.']


def test_the_same_formula_twice_is_an_error_also_with_other_spacing():
    document = doc(formulation('f1', ODE), formulation('f2', ODE.replace(' ', r'\,')))
    assert lint.errors(document) == [
        'item f2 (Mathematical Formulation): it has the same formula as f1. Keep one of them and change the '
        'references to the other.']


def test_symbols_are_required_and_need_a_quantity_also_given_as_bare_id():
    document = doc(formulation('f1', ODE, symbols=()),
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
    document = doc(quantity('q1', 'k = p q', symbols=(('k', 'q1'),)), formulation('f1', r'\sigma \equiv \mu + d'))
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
    judge = _document_problems(fakes.Services(), fakes.SCHEMA, toolbox, fakes.TRANSCRIPT)
    document = doc(model('m1', [('f1', 'contains-definition')]),
                   quantity('q1', 'k = p q', symbols=(('k', 'q1'), ('p', 'q1'))))
    first, second = judge({'document': document, 'claims': []}), judge({'document': document, 'claims': []})
    assert [problem[:30] for problem in first] == ['item m1 (Mathematical Model, m', 'Question: item q1 (Quantity): ']
    assert [problem[:30] for problem in second] == ['item m1 (Mathematical Model, m']
