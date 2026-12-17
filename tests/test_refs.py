'''Short refs in place of user: IDs, for the result and the worked example.'''
from mardmo_llm.benchmark import as_example
from mardmo_llm.refs import own_refs, ref_map, section_prefix


def test_section_prefixes_follow_the_refs_of_the_prompts():
    assert section_prefix('Mathematical Model') == 'm'
    assert section_prefix('Mathematical Formulation') == 'f'
    assert section_prefix('Quantity') == 'q'
    assert section_prefix('Research Problem') == 'rp'
    assert section_prefix(None) == 'i'


def test_a_user_ref_keeps_its_ref_and_a_uuid_gets_the_next_free_one():
    items = [{'id': 'q1', 'section': 'Quantity'},
             {'id': 'user:11111111-0000-4000-8000-000000000001', 'section': 'Quantity'},
             {'id': 'user:m1', 'section': 'Mathematical Model'},
             {'id': 'user:q1', 'section': 'Quantity'},
             {'id': 'mardi:Q42', 'section': 'Quantity'}]
    assert ref_map(items) == {'user:11111111-0000-4000-8000-000000000001': 'q2', 'user:m1': 'm1', 'user:q1': 'q3'}


def test_ids_references_and_claims_are_renamed_and_nothing_else():
    document = {'format': 'x', 'items': [
        {'id': 'user:c0000001-0001-4000-8000-000000000001', 'section': 'Mathematical Model',
         'answers': {'Name': 'logistic model', 'Formulation': [{'id': 'user:f1', 'text': 'logistic equation'}]},
         'blocks': {'Assumption': [{'Target': 'user:f1', 'Text': 'user: notes stay'}]}},
        {'id': 'user:f1', 'section': 'Mathematical Formulation', 'answers': {'Field': {'id': 'mardi:Q7'}}},
    ]}
    claims = [{'item': 'user:f1', 'key': 'Name'}, {'item': 'mardi:Q7', 'key': 'Name'}]
    renamed, renamed_claims = own_refs(document, claims)
    model, formulation = renamed['items']
    assert model['id'] == 'm1' and formulation['id'] == 'f1'
    assert model['answers']['Formulation'] == [{'id': 'f1', 'text': 'logistic equation'}]
    assert model['blocks']['Assumption'] == [{'Target': 'f1', 'Text': 'user: notes stay'}]
    assert formulation['answers'] == {'Field': {'id': 'mardi:Q7'}}
    assert renamed['format'] == 'x'
    assert renamed_claims == [{'item': 'f1', 'key': 'Name'}, {'item': 'mardi:Q7', 'key': 'Name'}]
    assert document['items'][0]['id'].startswith('user:')  # the input is left as it was


def test_a_document_without_user_ids_comes_back_as_it_is():
    document = {'items': [{'id': 'm1', 'section': 'Mathematical Model'}]}
    assert own_refs(document, None) == (document, [])
    assert own_refs(None) == (None, [])


def test_the_worked_example_shows_refs():
    truth = {'items': [{'id': 'mardi:Q5', 'section': 'Quantity', 'answers': {'Name': 'time'}},
                       {'id': 'user:2b9f-uuid', 'section': 'Mathematical Model',
                        'answers': {'Quantity': [{'id': 'mardi:Q5'}, {'id': 'user:9a1c-uuid'}]}},
                       {'id': 'user:9a1c-uuid', 'section': 'Quantity', 'answers': {'Name': 'population'}}]}
    example = as_example(truth)
    assert [item['id'] for item in example['items']] == ['mardi:Q5', 'm1', 'q1']
    assert example['items'][0] == {'id': 'mardi:Q5', 'section': 'Quantity'}
    assert example['items'][1]['answers']['Quantity'] == [{'id': 'mardi:Q5'}, {'id': 'q1'}]
