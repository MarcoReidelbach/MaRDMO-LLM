'''The review: what the model is asked, what counts of its answers, and what the user's decisions make of it.'''
import copy
import json
import threading
import time

import pytest

from mardmo_llm import lint, pages, pipeline
from mardmo_llm import review as reviews
from mardmo_llm.backends import (
    Cancelled,
    RecordingBackend,
    ReplayBackend,
    ResumingBackend,
    ScriptedBackend,
    send_all,
)
from mardmo_llm.config import Settings
from mardmo_llm.review import _parsed
from mardmo_llm.usage import Ledger

from . import fakes

LOGISTIC, EXPONENTIAL = 'dN/dt = rN(1-N/K)', 'dN/dt = rN'


def ref(identifier, text=None):
    return {'id': identifier, 'text': text or identifier}


def row(symbol, identifier):
    return {'Element Symbol': symbol, 'Element Quantity': ref(identifier)}


def documentation():
    '''Two models (m2 only cited), an analysis result, a task; the claims of some rows.'''
    def formula(identifier, name, tex, *symbols, properties=()):
        return {'id': identifier, 'section': 'Mathematical Formulation',
                'answers': {'Name': name, 'Formula': [tex], 'Properties': list(properties)},
                'blocks': {'element': [row(symbol, quantity) for symbol, quantity in symbols]}}

    def quantity(identifier, name, *properties):
        return {'id': identifier, 'section': 'Quantity', 'answers': {'Name': name, 'Properties': list(properties)}}
    items = [
        {'id': 'm1', 'section': 'Mathematical Model',
         'answers': {'Name': 'logistic model', 'Description': 'limited growth', 'TRelatant': [ref('t1')]},
         'blocks': {'model-to-formulation': [
             {'MM2MF': 'contains', 'MFRelatant': [ref('f3')]},
             {'MM2MF': 'contains-governing-equation', 'MFRelatant': [ref('f1')]}],
             'model-to-model': [{'IntraClassRelation': 'specializes', 'IntraClassElement': [ref('m2')],
                                 'Assumption': [ref('f3')]}]}},
        {'id': 'm2', 'section': 'Mathematical Model',
         'answers': {'Name': 'exponential model', 'TRelatant': [ref('t1'), ref('t2')]},
         'blocks': {'model-to-formulation': [{'MM2MF': 'contains-governing-equation', 'MFRelatant': [ref('f2')]}]}},
        formula('f1', 'logistic equation', LOGISTIC, ('N', 'q1'), ('r', 'q2'), ('K', 'q3'),
                properties=['is-dimensional']),
        formula('f2', 'exponential equation', EXPONENTIAL, ('N', 'q1'), ('r', 'q4')),
        formula('f3', 'equilibrium', 'N = K', ('N', 'q1'), ('K', 'q3')),
        quantity('q1', 'population', 'is-dimensional'), quantity('q2', 'growth rate', 'is-dimensional'),
        quantity('q3', 'capacity', 'is-dimensional'), quantity('q4', 'other rate'),
        {'id': 't1', 'section': 'Task', 'answers': {'Name': 'simulation'}},
        {'id': 't2', 'section': 'Task', 'answers': {'Name': 'fit'}},
        {'id': 'p1', 'section': 'Publication', 'blocks': {'publication-to-entity': [
            {'P2ME': 'invents', 'ModelEntityRelatant': [ref('m1'), ref('m2')]}]}},
    ]
    claims = [
        {'item': 'f1', 'key': 'Formula', 'basis': 'stated', 'evidence': {'page': 2, 'quote': '…'}, 'page_found': 2},
        {'item': 'm1', 'key': 'model-to-formulation #1', 'basis': 'inferred', 'reason': 'the equilibrium'},
        {'item': 'm1', 'key': 'model-to-formulation #2', 'basis': 'inferred', 'reason': 'the equation'},
        {'item': 'm2', 'key': 'Name', 'basis': 'inferred', 'reason': 'cited'},
        {'item': 'm2', 'key': 'model-to-formulation #1', 'basis': 'inferred', 'reason': 'the other equation'},
    ]
    return {'format': 'mardmo-documentation/1', 'catalog': fakes.CATALOG, 'items': items}, claims


def answer(value):
    return fakes.response(fakes.text(value if isinstance(value, str) else json.dumps(value)), stop='end_turn')


def check_of(request):
    '''Which check a request of the review is (``look`` for a second look).'''
    content = request['messages'][0]['content']
    if content[0]['type'] == 'image':
        return 'look'
    return {'<documentation>': 'delete', '<formulas>': 'formulas', '<quantities>': 'quantities'}[
        content[1]['text'].split('\n', 1)[0]]


def reviewed(answers, look=None, passes=3, **options):
    '''The review with ``answers[check]`` (one answer for every pass, or a list of one per pass).'''
    document, claims = documentation()
    counts = {}

    def script(request, number):
        check = check_of(request)
        turn = counts[check] = counts.get(check, -1) + 1
        if check == 'look':
            return answer(look(request, turn))
        given = answers.get(check, {'fix': [], 'checked': []})
        return answer(given[turn] if isinstance(given, list) else given)
    backend = ScriptedBackend(script)
    ledger = Ledger('claude-opus-5-5')
    options = {'images_of': lambda pdf, number: (b'a', b'b'), **options}
    found = reviews.review(document, claims, fakes.TRANSCRIPT, None, backend, ledger, 'claude-opus-5-5', 'high',
                           Settings(review=True, review_passes=passes), lambda text: None, **options)
    assert ledger.passes['review'].requests == len(backend.requests) == found['requests']
    return found, backend


def result(removed=(), suggestions=()):
    document, claims = documentation()
    return {'document': document, 'claims': claims, 'unresolved': ['item f3 (X): wrong', 'item f1 (X): wrong'],
            'review': {'removed': list(removed), 'suggestions': list(suggestions)}}


def removal(identifier, question='D1', page=2, into=None):
    return {'id': identifier, 'question': question, 'into': into, 'quote': 'q', 'verified': True, 'page': page,
            'reason': 'because'}


def ids(applied):
    return {item['id'] for item in applied['document']['items']}


def item(applied, identifier):
    return next(item for item in applied['document']['items'] if item['id'] == identifier)


# what is asked

def test_every_check_gets_the_paper_its_part_and_its_rules():
    found, backend = reviewed({})
    assert [check_of(request) for request in backend.requests] == ['delete', 'formulas', 'quantities'] * 3
    assert found == {'removed': [], 'suggestions': [], 'passes': 3, 'requests': 9, 'unanswered': 0}
    for request in backend.requests:
        paper, asked = (block['text'] for block in request['messages'][0]['content'])
        assert fakes.TRANSCRIPT in paper
        assert '## 3. ' in asked if check_of(request) != 'delete' else '## 1. ' in asked and '## 3. ' not in asked
    quantities = backend.requests[2]['messages'][0]['content'][1]['text']
    assert '"in": "f1 logistic equation"' in quantities


# what counts

def test_only_what_most_passes_name_counts():
    fix = {'id': 'f3', 'question': 'D1', 'action': 'delete', 'quote': 'a sentence of another paper', 'page': 1,
           'reason': 'an equilibrium'}
    other = {**fix, 'id': 'f1'}
    found, __ = reviewed({'delete': [{'fix': [fix, other]}, {'fix': [fix]}, {'fix': []}]})
    [removed] = found['removed']
    assert removed['id'] == 'f3' and removed['verified'] is False and removed['page'] == 1
    fix['quote'] = 'where N is the population size and K the carrying capacity'
    [removed] = reviewed({'delete': {'fix': [fix]}})[0]['removed']
    assert removed['verified'] is True and removed['page'] == 2        # where the quote is, not where it was said to be


@pytest.mark.parametrize('quote, verified, page', [
    ('The population grows as ... where N is the population size', True, 2),
    ('We study the logistic model … and a sentence that is not there', False, 1), ('...', False, 1), ('', False, 1)])
def test_a_shortened_quote_is_looked_for_part_by_part(quote, verified, page):
    fix = {'id': 'f3', 'question': 'D1', 'quote': quote, 'page': 1, 'reason': ''}
    [removed] = reviewed({'delete': {'fix': [fix]}})[0]['removed']
    assert (removed['verified'], removed['page']) == (verified, page)


def test_a_formula_that_differs_in_its_spacing_only_is_no_suggestion():
    same = {**FORMULA, 'verdict': 'misprint', 'right_formula': LOGISTIC.replace('=', r'\, = \;')}
    assert reviewed({'formulas': {'checked': [same]}})[0]['suggestions'] == []


@pytest.mark.parametrize('fix', [
    {'id': 'f9', 'question': 'D1'}, {'id': 'p1', 'question': 'D2'}, {'id': 'f3', 'question': 'D7'},
    {'id': 'm2', 'question': 'D4', 'into': 'm9'}, {'id': 'm2', 'question': 'D4', 'into': 'm2'},
    {'id': 'f3', 'question': 'D4', 'into': 'm1'}])
def test_a_finding_that_fits_no_item_is_left_out(fix):
    assert reviewed({'delete': {'fix': [fix]}})[0]['removed'] == []


def test_a_single_backslash_does_not_lose_the_answer():
    text = (r'{"checked": [{"id": "f1", "difference": "adds \(-2a\\dot{V}\)", '
            r'"right": "\\left\{x\\right\}\frac{1}{2}\n"}]}')
    assert _parsed({'content': [{'type': 'text', 'text': text}]}, 'checked') == [
        {'id': 'f1', 'difference': r'adds \(-2a\dot{V}\)', 'right': '\\left\\{x\\right\\}\\frac{1}{2}\n'}]
    right = [{'id': 'f1', 'right': '\\nu \\"é" \\\\ \\u_1 \n / \\underline{x}'}]
    for ascii_only in (True, False):
        text = json.dumps({'checked': right}, ensure_ascii=ascii_only)
        assert _parsed({'content': [{'type': 'text', 'text': text}]}, 'checked') == right


def test_an_answer_that_cannot_be_read_counts_as_one_without_findings():
    fix = {'id': 'f3', 'question': 'D1', 'quote': '', 'page': 1, 'reason': ''}
    found, __ = reviewed({'delete': ['no JSON', {'fix': [fix]}, {'fix': 'none'}]})
    assert found['removed'] == [] and found['unanswered'] == 2
    found, __ = reviewed({'delete': ['{"fix": [', {'fix': [fix]}, {'fix': [fix]}]})
    assert [removed['id'] for removed in found['removed']] == ['f3'] and found['unanswered'] == 1


FORMULA = {'id': 'f1', 'verdict': 'copied wrongly', 'paper': 'dN/dt = rN(1-N^2/K)', 'difference': 'a square is missing',
           'neighbour': 'Eq. (2) has the square', 'right_formula': 'dN/dt = rN(1-N^2/K)+B'}


def printed(version):
    '''A look that finds *version* printed ("ours", "theirs", or another answer).'''
    def look(request, turn):
        text = request['messages'][0]['content'][-1]['text']
        assert 'page 2 of a paper' in text and '{' + 'cases}' not in text
        ours_first = text.index(LOGISTIC) < text.index(FORMULA['paper'])
        where = {'ours': 'A' if ours_first else 'B', 'theirs': 'B' if ours_first else 'A'}
        return {'seen': [{'n': 1, 'places': '', 'printed': where.get(version, version)}]}
    return look


@pytest.mark.parametrize('version, stays', [('theirs', True), ('ours', False), ('same', False), ('condition', False),
                                            ('neither', False)])
def test_a_formula_that_differs_is_looked_at_on_its_page(version, stays):
    found, backend = reviewed({'formulas': {'checked': [FORMULA]}}, printed(version))
    looks = [request['messages'][0]['content'] for request in backend.requests if check_of(request) == 'look']
    assert len(looks) == 2 and [block['type'] for block in looks[0]] == ['image', 'image', 'text']
    first, second = (look[-1]['text'].index(LOGISTIC) < look[-1]['text'].index(FORMULA['paper']) for look in looks)
    assert first != second                                             # the two versions change places
    assert [suggestion['id'] for suggestion in found['suggestions']] == (['f1'] if stays else [])


def test_a_misprint_of_the_paper_needs_no_second_look():
    found, backend = reviewed({'formulas': {'checked': [{**FORMULA, 'verdict': 'misprint'}]}})
    assert 'look' not in map(check_of, backend.requests)
    [suggestion] = found['suggestions']
    assert suggestion['reason'] == 'Eq. (2) has the square' and suggestion['page'] == 2
    assert suggestion['missing'] == ['B']


def test_without_the_page_a_difference_is_not_reported():
    def broken(pdf, number):
        raise pages.PagesError('no poppler')
    assert reviewed({'formulas': {'checked': [FORMULA]}}, images_of=broken)[0]['suggestions'] == []


@pytest.mark.parametrize('right, change', [
    ('dimensionless, a ratio', ['is-dimensionless']), ('is-dimensional (time)', None), ('not dimensionless', None),
    ('dimensional or dimensionless', None), ('Remove the property.', None)])
def test_a_wrong_property_is_changed_only_where_it_is_clear(right, change):
    found, __ = reviewed({'quantities': {'checked': [
        {'id': 'q1', 'verdict': 'wrong property', 'paper': 'a share', 'right': right},
        {'id': 'q2', 'verdict': 'right'}, {'id': 'q3', 'verdict': 'wrong meaning', 'right': ''}]}})
    [suggestion] = found['suggestions']
    assert suggestion['key'] == 'quantity-q1'
    assert suggestion['change'] == ({'Properties': change} if change else None)


def test_a_dimensional_formula_of_dimensionless_quantities_is_found_without_the_model():
    document, claims = documentation()
    for entry in document['items']:
        if entry['section'] == 'Quantity':
            entry['answers']['Properties'] = ['is-dimensionless']
    assert lint.dimensional_by_mistake(document['items']) == ['f1']
    [suggestion] = reviews._scaled(document['items'])
    assert suggestion['change'] == {'Properties': ['is-dimensionless']}


# what the decisions make of it

def test_without_a_review_the_result_stays_as_it_is():
    plain = {**result(), 'review': None}
    assert reviews.applied(plain) is plain


def test_a_removed_item_leaves_no_trace_and_the_claims_keep_their_rows():
    before = result([removal('f3')])
    kept = copy.deepcopy(before)
    after = reviews.applied(before)
    assert before == kept                                              # the result itself stays whole
    assert ids(after) == ids({'document': before['document']}) - {'f3'}
    assert 'f3' not in json.dumps(after['document'])
    model = item(after, 'm1')
    assert [link['MFRelatant'][0]['id'] for link in model['blocks']['model-to-formulation']] == ['f1']
    # the relation to m2 stays without its assumption
    assert model['blocks']['model-to-model'] == [
        {'IntraClassRelation': 'specializes', 'IntraClassElement': [ref('m2')]}]
    # the claim on the second row is now one on the first
    assert [claim['reason'] for claim in after['claims'] if claim['key'] == 'model-to-formulation #1'
            and claim['item'] == 'm1'] == ['the equation']
    assert after['unresolved'] == ['item f1 (X): wrong']


def test_a_group_is_restored_as_a_whole():
    before = result([removal('f3'), removal('q4', page=5), removal('m2', 'D2')])
    after = reviews.applied(before, {'restored': ['D2-2']})
    assert {'m2', 'f2'} <= ids(after) and 'f3' not in ids(after)
    assert [(group['key'], group['restored']) for group in after['reviewed']['groups']] == [
        ('D1-2', False), ('D2-2', True)]                               # q4 stays: f2 needs it again
    everything = reviews.applied(before, {'restored': ['D1-2', 'D1-5', 'D2-2']})
    assert everything['document'] == before['document'] and everything['claims'] == before['claims']


def test_a_quantity_that_a_formula_needs_stays():
    after = reviews.applied(result([removal('q3')]))
    assert 'q3' in ids(after) and after['reviewed']['groups'] == [] and after['reviewed']['count'] == 0


def test_what_only_a_removed_model_had_goes_with_it():
    after = reviews.applied(result([removal('m2', 'D2')]))
    assert ids(after) == {'m1', 'f1', 'f3', 'q1', 'q2', 'q3', 't1', 'p1'}
    [group] = after['reviewed']['groups']
    assert sorted(group['along']) == ['exponential equation', 'fit', 'other rate']
    assert item(after, 'p1')['blocks']['publication-to-entity'] == [
        {'P2ME': 'invents', 'ModelEntityRelatant': [ref('m1')]}]


def test_another_form_of_a_model_is_merged_into_it():
    after = reviews.applied(result([removal('m2', 'D4', into='m1')]))
    model = item(after, 'm1')
    assert 'm2' not in ids(after) and {'f2', 'q4', 't2'} <= ids(after)
    assert [link['MFRelatant'][0]['id'] for link in model['blocks']['model-to-formulation']] == ['f3', 'f1', 'f2']
    assert 'model-to-model' not in model['blocks']                     # it was related to its other form
    assert [task['id'] for task in model['answers']['TRelatant']] == ['t1', 't2']
    assert item(after, 'p1')['blocks']['publication-to-entity'][0]['ModelEntityRelatant'] == [ref('m1')]
    assert {'item': 'm1', 'key': 'model-to-formulation #3', 'basis': 'inferred', 'reason': 'the other equation'} \
        in after['claims']


def test_nothing_is_removed_if_no_model_would_be_left():
    before = result([removal('m1'), removal('m2'), removal('f3')])
    after = reviews.applied(before)
    assert after['document'] == before['document'] and after['reviewed']['no_model'] is True


def test_a_model_is_not_merged_into_a_removed_one():
    after = reviews.applied(result([removal('m1', 'D4', into='m2'), removal('m2', 'D2')]))
    assert 'm1' in ids(after) and 'm2' not in ids(after)
    assert [group['key'] for group in after['reviewed']['groups']] == ['D2-2']


def test_models_merged_into_each_other_stay():
    after = reviews.applied(result([removal('m1', 'D4', into='m2'), removal('m2', 'D4', into='m1')]))
    assert {'m1', 'm2'} <= ids(after)


def suggestion(change, key='formula-f1', identifier='f1', missing=()):
    return {'key': key, 'kind': key.split('-')[0], 'id': identifier, 'verdict': 'copied wrongly', 'page': 2,
            'place': None, 'reason': 'a square is missing', 'current': LOGISTIC, 'proposed': 'x = y',
            'missing': list(missing), 'change': change}


def test_a_suggestion_changes_the_documentation_only_when_accepted():
    before = result([], [suggestion({'Formula': ['x = y']}, missing=['y'])])
    undecided = reviews.applied(before)
    assert item(undecided, 'f1')['answers']['Formula'] == [LOGISTIC]
    assert undecided['reviewed']['hints'] == ['Suggestion of the review, not decided: logistic equation: x = y']
    rejected = reviews.applied(before, {'suggestions': {'formula-f1': 'reject'}})
    assert item(rejected, 'f1')['answers']['Formula'] == [LOGISTIC] and rejected['reviewed']['hints'] == []
    accepted = reviews.applied(before, {'suggestions': {'formula-f1': 'accept'}})
    assert item(accepted, 'f1')['answers']['Formula'] == ['x = y']
    assert accepted['reviewed']['hints'] == ['Add the symbols y to the formula "logistic equation".']
    [claim] = [claim for claim in accepted['claims'] if (claim['item'], claim['key']) == ('f1', 'Formula')]
    assert claim['basis'] == 'inferred' and claim['evidence'] is None and 'a square is missing' in claim['reason']
    assert before['claims'][0]['basis'] == 'stated'


def test_an_accepted_suggestion_the_program_cannot_make_is_a_hint():
    before = result([], [suggestion(None, 'quantity-q2', 'q2'), suggestion(None, 'quantity-f3', 'f3')])
    after = reviews.applied(before, {'suggestions': {'quantity-q2': 'accept', 'quantity-f3': 'reject'}})
    assert after['reviewed']['hints'] == ['To change after the import: growth rate: x = y']


def test_suggestions_on_removed_items_are_not_shown():
    after = reviews.applied(result([removal('f3')], [suggestion(None, 'formula-f3', 'f3')]))
    assert after['reviewed']['suggestions'] == [] and after['reviewed']['hints'] == []


# in the pipeline

@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / 'logistic.pdf'
    path.write_bytes(fakes.pdf('Logistic growth', 'The population grows.'))
    return path


def claude_with_review(request, number):
    if len(request['messages'][0]['content']) == 2 and 'tools' not in request and 'system' not in request:
        return answer({'fix': [], 'checked': [{'id': 'q1', 'verdict': 'wrong meaning', 'right': 'biomass'}]})
    return fakes.claude()(request, number)


def test_the_review_is_off_unless_the_site_turns_it_on(pdf):
    def run(backend, **overrides):
        return pipeline.run(pdf, fakes.CATALOG, fakes.Services(), backend, fakes.PUBLICATION, overrides=overrides,
                            log=lambda text: None)
    plain = run(ScriptedBackend(fakes.claude()))
    assert plain['review'] is None and 'review' not in plain['usage']['passes']
    found = run(ScriptedBackend(claude_with_review), review=True)
    assert found['document'] == plain['document']                      # the result stays whole
    assert found['usage']['passes']['review']['requests'] == 9
    assert [suggestion['key'] for suggestion in found['review']['suggestions']] == ['quantity-q1']
    assert 'review: 0 items to remove, 1 suggestions' in pipeline.summary(found)


@pytest.mark.parametrize('wrong', [0, -1, 1.5, None])
def test_the_numbers_of_the_review_are_checked(wrong):
    with pytest.raises(ValueError, match='review_passes'):
        Settings(review_passes=wrong)


# requests at the same time

class Slow:
    '''Answers a request with its number; notes how many were out at the same time.'''

    def __init__(self, fail=()):
        self.lock, self.out, self.most, self.asked, self.fail = threading.Lock(), 0, 0, [], set(fail)

    def send(self, request):
        with self.lock:
            self.out += 1
            self.most = max(self.most, self.out)
            self.asked.append(request['n'])
        time.sleep(0.01 * (3 - request['n'] % 3))
        with self.lock:
            self.out -= 1
        if request['n'] in self.fail:
            raise RuntimeError('broken')
        return {'n': request['n']}


class Store:
    def __init__(self, entries=(), cancel_after=None):
        self.entries, self.cancel_after, self.threads = list(entries), cancel_after, set()

    def load(self):
        return self.entries

    def save(self, entries):
        self.threads.add(threading.get_ident())
        self.entries = list(entries)

    def cancelled(self):
        self.threads.add(threading.get_ident())
        return self.cancel_after is not None and len(self.entries) >= self.cancel_after


REQUESTS = [{'n': n} for n in (0, 1, 2, 3, 4, 5, 5, 5)]                # the same request three times


def test_a_batch_keeps_its_order_and_its_limit():
    inner, store = Slow(), Store()
    assert send_all(ResumingBackend(inner, store), REQUESTS, 3) == REQUESTS
    assert 1 < inner.most <= 3 and len(store.entries) == len(REQUESTS)
    assert store.threads == {threading.get_ident()}                    # the store is asked by the caller only


def test_an_interrupted_batch_goes_on_with_what_is_missing():
    store = Store()
    with pytest.raises(RuntimeError, match='broken'):
        send_all(ResumingBackend(Slow(fail=[4]), store), REQUESTS, 2)
    done = len(store.entries)
    assert 0 < done < len(REQUESTS)
    inner = Slow()
    again = ResumingBackend(inner, store)
    assert send_all(again, REQUESTS, 2) == REQUESTS
    assert len(inner.asked) == len(REQUESTS) - done and again.replayed == done
    assert again.send({'n': 9}) == {'n': 9} and len(store.entries) == len(REQUESTS) + 1


def test_a_batch_stops_when_the_run_is_cancelled():
    inner, store = Slow(), Store(cancel_after=2)
    with pytest.raises(Cancelled):
        send_all(ResumingBackend(inner, store), REQUESTS, 2)
    assert len(inner.asked) < len(REQUESTS)


def test_a_batch_is_recorded_and_replayed(tmp_path):
    path = tmp_path / 'recording.json'
    backend = RecordingBackend(ScriptedBackend(lambda request, number: {'number': number}), path)
    recorded = send_all(backend, REQUESTS, 3)
    assert send_all(ReplayBackend(path), REQUESTS, 3) == recorded
