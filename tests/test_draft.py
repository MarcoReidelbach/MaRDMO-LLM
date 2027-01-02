'''The draft of the relate pass: the documentation written in parts and corrected by patches.'''
import pytest

from mardmo_llm.backends import ScriptedBackend
from mardmo_llm.draft import Draft
from mardmo_llm.loop import PassError, run_pass
from mardmo_llm.pipeline import _document_problems
from mardmo_llm.provenance import without_quotes
from mardmo_llm.tools import Toolbox
from mardmo_llm.usage import Ledger

from . import fakes

PAPER = fakes.document()['items'][-1]
'''The publication, linked to the model m1.'''


def model(identifier='m1', name='logistic growth model'):
    return {'id': identifier, 'section': 'mathematical-model', 'answers': {'name': name}}


def claim(item, key='name'):
    return {'item': item, 'key': key, 'basis': 'inferred', 'evidence': None, 'reason': 'Named so in the paper.'}


def test_a_documentation_in_parts():
    draft = Draft(fakes.SCHEMA)
    items = fakes.document()['items']
    assert draft.put({'items': items[:1], 'claims': [claim('m1')]}) == (
        '1 items put (0 of them replaced), 1 claims. The draft has 1 items. Call finish_document when it '
        'is complete.', False)
    assert draft.put({'items': items[1:], 'claims': []})[1] is False
    assert draft.result() == {'document': fakes.document(), 'claims': [claim('m1')]}


def test_an_item_put_again_replaces_it_in_its_place():
    draft = Draft(fakes.SCHEMA)
    draft.put({'items': [model('m1'), model('m2', 'other model')], 'claims': [claim('m1')]})
    text, error = draft.put({'items': [model('m1', 'logistic model')], 'claims': [claim('m1')]})
    assert not error and '1 of them replaced' in text
    assert [item['answers']['name'] for item in draft.result()['document']['items']] == [
        'logistic model', 'other model']
    assert draft.result()['claims'] == [claim('m1')]


def test_a_call_with_a_problem_is_not_taken_at_all():
    draft = Draft(fakes.SCHEMA)
    text, error = draft.put({'items': [model('m1'), {'section': 'quantity'},
                                       {'id': 'x', 'section': 'computational-task'},
                                       {'id': 'f1', 'section': 'formula', 'colour': 'red'}],
                             'claims': [claim('q9'), 'stated']})
    assert error
    assert text.splitlines() == [
        'Nothing was put into the draft:',
        '- item 2: give every item its ID (the portal or Wikidata ID, or a ref of yours).',
        "- x: 'computational-task' is no section; the sections are mathematical-model, formula, quantity, "
        'publication.',
        "- f1: Additional properties are not allowed ('colour' was unexpected) (at the item).",
        "- claim 1: 'q9' is no item of the draft or of this call.",
        '- claim 2: a claim is an object with item, key, basis, evidence and reason.',
    ]
    assert draft.result()['document']['items'] == []


def test_removed_items_take_their_claims_with_them():
    draft = Draft(fakes.SCHEMA)
    draft.put({'items': [model('m1'), model('m2')], 'claims': [claim('m1'), claim('m2')]})
    assert draft.remove({'ids': ['m2', 'm7']}) == ('1 items removed. The draft has 1 items. Not in the draft: m7.',
                                                   False)
    assert draft.result()['claims'] == [claim('m1')]


# The draft in the loop

def _run(answers, **options):
    '''run_pass with a Claude that gives *answers* (lists of tool uses) one after the other.'''
    backend = ScriptedBackend(lambda request, number: fakes.response(*answers[number - 1]))
    request = {'messages': [{'role': 'user', 'content': [fakes.text('Go.')]}]}
    result = run_pass('relate', request, backend, options.pop('toolbox', Toolbox(fakes.Services(), fakes.CATALOG)),
                      Ledger('claude-opus-5-5'), options.pop('submit', 'finish_document'), **options)
    return result, backend


def test_the_draft_tools_belong_to_the_relate_pass():
    (result, __, __), backend = _run([[fakes.tool_use(1, 'put_items', {'items': [model()], 'claims': []})],
                                      [fakes.tool_use(2, 'submit_inventory', {'items': []})]],
                                     submit='submit_inventory')
    sent_back = backend.requests[1]['messages'][-1]['content'][0]
    assert sent_back['is_error'] is True
    assert sent_back['content'] == 'put_items belongs to the relate pass; this pass ends with submit_inventory.'


def test_an_empty_draft_is_sent_back():
    draft = Draft(fakes.SCHEMA)
    toolbox = Toolbox(fakes.Services(), fakes.CATALOG)
    put = fakes.tool_use(2, 'put_items', {'items': [model(), PAPER], 'claims': []})
    (result, problems, __), backend = _run(
        [[fakes.tool_use(1, 'finish_document', {})], [put, fakes.tool_use(3, 'finish_document', {})]],
        toolbox=toolbox, judge=_document_problems(fakes.Services(), fakes.SCHEMA, toolbox, fakes.TRANSCRIPT,
                                                  fakes.PUBLICATION),
        rounds=1, local={'put_items': draft.put, 'remove_items': draft.remove}, collect=lambda _: draft.result())
    assert backend.requests[1]['messages'][-1]['content'][0]['content'] == (
        "MaRDMO's checks found problems in the documentation. Correct the items concerned with put_items (each "
        'item again whole; only the items that change) or remove_items, then call finish_document again. A line '
        'that begins with "Question:" asks you to look again: change the item if the question shows a mistake, '
        'otherwise leave it as it is; a question is asked only once.\n'
        '- The draft has no items: write the documentation with put_items first.')
    assert problems == [] and result['document']['items'] == [model(), PAPER]


def test_a_wikidata_item_on_the_portal_is_sent_back_with_the_portal_id():
    def duplicates(document):
        return [{'item': 'wikidata:Q736352', 'number': 1, 'rule': 'wikidata', 'portal': 'mardi:Q7283716',
                 'action': 'reuse', 'reasons': []},
                {'item': 'wikidata:Q42', 'number': 2, 'rule': 'wikidata', 'portal': 'mardi:Q9',
                 'action': 'replace', 'reasons': []},
                {'item': 'm1', 'number': 3, 'rule': 'label', 'portal': 'mardi:Q8', 'action': 'rename', 'reasons': []}]
    toolbox = Toolbox(fakes.Services(), fakes.CATALOG)
    toolbox.seen |= {'wikidata:Q736352', 'wikidata:Q42'}
    judge = _document_problems(fakes.Services(duplicates=duplicates), fakes.SCHEMA, toolbox, fakes.TRANSCRIPT,
                               fakes.PUBLICATION)
    document = {'format': 'mardmo-documentation/1', 'catalog': fakes.CATALOG,
                'items': [{'id': 'wikidata:Q736352', 'section': 'mathematical-model'},
                          {**PAPER, 'blocks': {'publication-to-item': [
                              {'relation': 'uses', 'items': [{'id': 'wikidata:Q736352'}]}]}}]}
    assert judge({'document': document, 'claims': []}) == [
        'wikidata:Q736352 is on the MaRDI Portal as mardi:Q7283716: use mardi:Q7283716 in its place (look at it '
        'with the item tool), and change the references to it.']
    # The portal ID counts as returned by a tool; a twin MaRDMO would not reuse is left alone
    assert 'mardi:Q7283716' in toolbox.seen and 'mardi:Q9' not in toolbox.seen


def _quantities(number, quoted):
    items = [{'id': f'q{n}', 'section': 'quantity', 'answers': {'name': f'quantity {n}'}} for n in range(number)]
    evidence = {'page': 1, 'locator': 'Eq. (1)', 'quote': 'dN/dt = rN(1 - N/K)'}
    claims = [{**claim(item['id']), 'basis': 'stated', 'evidence': evidence, 'reason': None} if n < quoted
              else claim(item['id']) for n, item in enumerate(items)]
    return {'items': [*items, {'id': 'mardi:Q1', 'section': 'quantity'}, PAPER]}, claims


def test_a_documentation_almost_without_quotes_is_asked_for_them():
    assert without_quotes(*_quantities(12, 3)).startswith('Question: only 3 of the 12 new items have a claim')
    assert without_quotes(*_quantities(12, 4)) is None
    assert without_quotes(*_quantities(9, 0)) is None


def test_the_quotes_are_asked_for_once():
    document, claims = _quantities(12, 0)
    judge = _document_problems(fakes.Services(), {}, Toolbox(fakes.Services(), fakes.CATALOG), fakes.TRANSCRIPT,
                               fakes.PUBLICATION)
    asked = [[problem for problem in judge({'document': document, 'claims': claims}) if 'claim with a quote' in problem]
             for __ in range(2)]
    assert len(asked[0]) == 1 and asked[1] == []


def test_quotes_are_put_without_the_items():
    draft = Draft(fakes.SCHEMA)
    draft.put({'items': [model('m1')], 'claims': [claim('m1')]})
    stated = {**claim('m1'), 'basis': 'stated'}
    assert draft.put({'items': [], 'claims': [stated]})[1] is False
    assert draft.result()['claims'] == [stated] and len(draft.result()['document']['items']) == 1


# The most requests of the pass

def _limited(answers, turns, judge, rounds=3):
    '''The relate pass with at most *turns* requests; its result and what it logged.'''
    draft, told = Draft(fakes.SCHEMA), []
    (result, problems, __), __ = _run(
        answers, judge=judge, rounds=rounds, turns=turns, log=told.append,
        local={'put_items': draft.put, 'remove_items': draft.remove}, collect=lambda _: draft.result())
    return result, problems, told


def _named_well(result):
    return [f'{item["id"]}: no good name' for item in result['document']['items']
            if 'growth' not in item['answers']['name']]


def test_a_draft_submitted_with_the_last_request_is_kept():
    put = fakes.tool_use(1, 'put_items', {'items': [model('m1'), model('m2', 'other')], 'claims': [claim('m1')]})
    result, problems, told = _limited([[put], [fakes.tool_use(2, 'finish_document', {})]], 2, _named_well)
    assert [item['id'] for item in result['document']['items']] == ['m1', 'm2']
    assert result['claims'] == [claim('m1')]
    assert problems == ['m2: no good name']
    assert told == ['relate: 2 requests used up, the result is kept with 1 problems left']


def test_a_draft_repaired_up_to_the_last_request_is_judged_again():
    put = fakes.tool_use(3, 'put_items', {'items': [model('m1', 'one'), model('m2', 'other')], 'claims': []})
    repair = fakes.tool_use(4, 'put_items', {'items': [model('m2', 'growth model')], 'claims': []})
    result, problems, __ = _limited([[put], [fakes.tool_use(5, 'finish_document', {})], [repair]], 3, _named_well)
    assert [item['answers']['name'] for item in result['document']['items']] == ['one', 'growth model']
    assert problems == ['m1: no good name']


def test_a_draft_never_submitted_is_no_result():
    put = fakes.tool_use(6, 'put_items', {'items': [model('m1')], 'claims': []})
    with pytest.raises(PassError, match='relate: no result after 2 requests'):
        _limited([[put], [put]], 2, _named_well)
