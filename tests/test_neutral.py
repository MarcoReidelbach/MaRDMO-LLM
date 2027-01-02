import json

from mardmo_llm import benchmark
from mardmo_llm.neutral import load, set_aside


def ref(identifier):
    return {'id': identifier, 'text': identifier}


def item(identifier, section, name, **blocks):
    return {'id': identifier, 'section': section, 'answers': {'name': name}, 'blocks': blocks}


def symbol(quantity):
    return {'symbol': quantity, 'quantity': ref(quantity)}


DOCUMENT = {'format': 'mardmo-exchange', 'catalog': 'mardmo-model-catalog', 'items': [
    item('pub', 'publication', 'paper', **{'publication-to-item': [
        {'relation': 'invents', 'items': [ref('m1'), ref('m2')]},
        {'relation': 'uses', 'items': [ref('m2')]}]}),
    item('m1', 'mathematical-model', 'Logistic model', **{
        'model-to-formula': [{'relation': 'contains-governing-equation', 'items': [ref('f1')]}],
        'model-to-model': [{'relation': 'generalizes', 'items': [ref('m2')],
                            'assumptions': [ref('a2')]}]}),
    item('m2', 'mathematical-model', 'Korf growth model', **{
        'model-to-formula': [{'relation': 'contains-governing-equation', 'items': [ref('f2')]}]}),
    item('f1', 'formula', 'logistic equation', symbols=[symbol('q_shared')]),
    item('f2', 'formula', 'Korf equation', symbols=[symbol('q_shared'), symbol('q2')]),
    item('a2', 'formula', 'assumption', symbols=[symbol('q2')]),
    item('q_shared', 'quantity', 'population size'),
    item('q2', 'quantity', 'Korf parameter'),
    item('q_alone', 'quantity', 'something of no item'),
]}
NEUTRAL = {'why': 'listed only', 'models': ['korf  Growth-Model']}


def test_a_neutral_model_goes_with_what_only_it_reaches():
    document, removed = set_aside(DOCUMENT, NEUTRAL)
    assert removed == ['a2', 'f2', 'm2', 'q2']
    assert [entry['id'] for entry in document['items']] == ['pub', 'm1', 'f1', 'q_shared', 'q_alone']
    publication, model = document['items'][0], document['items'][1]
    assert publication['blocks']['publication-to-item'] == [{'relation': 'invents', 'items': [ref('m1')]}]
    assert 'model-to-model' not in model['blocks']
    assert model['blocks']['model-to-formula'] == DOCUMENT['items'][1]['blocks']['model-to-formula']
    assert len(DOCUMENT['items']) == 9 and DOCUMENT['items'][0]['blocks']['publication-to-item'][1]


def test_without_a_list_or_a_matching_model_nothing_goes():
    assert set_aside(DOCUMENT, None) == (DOCUMENT, [])
    assert set_aside(DOCUMENT, {'models': ['Gompertz growth model']}) == (DOCUMENT, [])


def test_a_neutral_list_is_found_by_the_paper(tmp_path):
    (tmp_path / 'p.json').write_text(json.dumps(NEUTRAL))
    assert load(tmp_path, 'p') == NEUTRAL
    assert load(tmp_path, 'q') is None and load(None, 'p') is None


def test_the_score_sees_the_document_without_the_neutral_models(tmp_path):
    truth = tmp_path / 'p.json'
    truth.write_text(json.dumps({'items': []}))
    (tmp_path / 'neutral').mkdir()
    (tmp_path / 'neutral' / 'p.json').write_text(json.dumps(NEUTRAL))
    seen = []
    result = {'document': DOCUMENT, 'set_aside': ['old']}
    benchmark.scored(result, 'p', truth, lambda extraction, expected: seen.append(extraction) or {},
                     tmp_path / 'neutral')
    assert len(seen[0]['items']) == 5 and result['set_aside'] == ['a2', 'f2', 'm2', 'q2']
    benchmark.scored(result, 'p', truth, lambda extraction, expected: seen.append(extraction) or {})
    assert seen[1] is DOCUMENT and 'set_aside' not in result
