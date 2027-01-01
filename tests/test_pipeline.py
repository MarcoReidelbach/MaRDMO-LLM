'''The pipeline with a scripted Claude and stand-in services: no RDMO, no key.'''
import json

import pytest

import mardmo_llm
from mardmo_llm import pipeline, version
from mardmo_llm.backends import BackendError, RecordingBackend, ReplayBackend, ScriptedBackend
from mardmo_llm.loop import PassError
from mardmo_llm.tools import Toolbox

from . import fakes


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / 'logistic.pdf'
    path.write_bytes(b'%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n2 0 obj << /Type /Page >> endobj\n'
                     b'3 0 obj << /Type /Pages >> endobj\n')
    return path


def run(pdf, backend, services=None, **overrides):
    return pipeline.run(pdf, fakes.CATALOG, services or fakes.Services(), backend, fakes.PUBLICATION,
                        overrides=overrides, log=lambda text: None)


def test_a_paper_becomes_a_documentation_with_provenance_and_usage(pdf):
    backend = ScriptedBackend(fakes.claude())
    result = run(pdf, backend)
    assert result['document'] == fakes.document()
    assert result['unresolved'] == []
    stated, inferred = result['claims']
    assert stated['verified'] is True and stated['page_found'] == 2
    assert inferred['verified'] is False
    assert set(result['usage']['passes']) == {'transcribe', 'inventory', 'match', 'relate'}
    # transcribe, inventory, match (search, submit), relate (two parts and finish)
    assert result['usage']['total']['requests'] == len(backend.requests) == 5
    assert result['usage']['total']['cost'] > 0
    assert [call['tool'] for call in result['tool_calls']] == ['search', 'put_items', 'put_items']
    assert result['tool_calls'][1]['input'] == {'items': ['m1'], 'claims': 0}


def test_made_up_user_ids_become_short_refs(pdf):
    '''user: IDs the model makes up would be identities in MaRDMO: the result has refs in their place.'''
    result = run(pdf, ScriptedBackend(fakes.claude(user_ids=True)))
    assert result['unresolved'] == []
    assert result['document'] == fakes.document()
    assert [claim['item'] for claim in result['claims']] == ['f1', 'm1']
    assert result['claims'][0]['verified'] is True


def test_every_pass_starts_with_the_same_prefix(pdf):
    '''Tools, system prompt and transcript are the same in every pass: they stay cached.'''
    backend = ScriptedBackend(fakes.claude())
    run(pdf, backend)
    firsts = [request for request in backend.requests[1:] if len(request['messages']) == 1]
    assert len(firsts) == 3
    prefixes = [(request['tools'], request['system'], request['messages'][0]['content'][0]) for request in firsts]
    assert prefixes[0] == prefixes[1] == prefixes[2]
    assert firsts[0]['messages'][0]['content'][0]['cache_control'] == {'type': 'ephemeral'}
    assert firsts[0]['system'][-1]['cache_control'] == {'type': 'ephemeral'}
    assert [tool['name'] for tool in firsts[0]['tools']] == sorted(tool['name'] for tool in firsts[0]['tools'])


def test_an_invented_id_is_sent_back_and_corrected(pdf):
    backend = ScriptedBackend(fakes.claude(foreign_first=True))
    result = run(pdf, backend)
    assert result['unresolved'] == []
    by_id = {item['id']: item for item in result['document']['items']}
    assert by_id == {item['id']: item for item in fakes.document()['items']}
    repair = [request for request in backend.requests if len(request['messages']) == 3][-1]
    sent_back = repair['messages'][-1]['content'][-1]
    assert sent_back['is_error'] is True and 'mardi:Q999999 did not come from a tool' in sent_back['content']


def test_what_stays_wrong_after_the_rounds_is_reported(pdf):
    result = run(pdf, ScriptedBackend(fakes.claude(foreign_first='always')), repair_rounds=1)
    assert result['unresolved'] == ['mardi:Q999999 did not come from a tool in this run: search for the item and '
                                    'use an ID the tools return, or create the item new.']


def test_the_problems_of_mardmos_checks_go_back(pdf):
    seen = []

    def problems(document):
        seen.append(document)
        if len(seen) == 1:
            return [{'item': 'f1', 'number': 2, 'section': 'Mathematical Formulation', 'field': 'Formula',
                     'message': 'The formula is not valid TeX.'}]
        return []
    services = fakes.Services(problems)
    backend = ScriptedBackend(fakes.claude())
    result = run(pdf, backend, services)
    assert result['unresolved'] == [] and len(services.checked) == 2
    assert 'item f1 (Mathematical Formulation, Formula): The formula is not valid TeX.' in \
        backend.requests[-1]['messages'][-1]['content'][-1]['content']


def test_a_refusal_ends_the_run(pdf):
    with pytest.raises(PassError, match='match: the model declined \\(cyber\\)'):
        run(pdf, ScriptedBackend(fakes.claude(refuse='match')))


def test_a_pass_without_its_submit_tool_is_reminded(pdf):
    backend = ScriptedBackend(fakes.claude(silent='inventory'))
    run(pdf, backend)
    reminder = [request for request in backend.requests if len(request['messages']) == 3][0]
    assert reminder['messages'][-1]['content'][0]['text'] == 'End this pass with the tool submit_inventory.'


def test_the_transcript_is_kept_by_the_papers_hash(pdf, tmp_path):
    first = ScriptedBackend(fakes.claude())
    run(pdf, first, cache_dir=str(tmp_path / 'cache'))
    second = ScriptedBackend(fakes.claude())
    run(pdf, second, cache_dir=str(tmp_path / 'cache'))
    assert len(second.requests) == len(first.requests) - 1
    assert (tmp_path / 'cache' / f'{pipeline.paper_hash(pdf)}.md').read_text() == fakes.TRANSCRIPT


def test_a_recorded_run_replays_without_the_api(pdf, tmp_path):
    recording = tmp_path / 'run.json'
    recorded = run(pdf, RecordingBackend(ScriptedBackend(fakes.claude(foreign_first=True)), recording))
    replayed = run(pdf, ReplayBackend(recording))
    for key in ('document', 'claims', 'unresolved', 'inventory', 'matches', 'usage', 'tool_calls'):
        assert replayed[key] == recorded[key]
    assert 'JVBER' not in recording.read_text()      # the PDF is stored by its hash only


def test_a_changed_prompt_is_not_in_the_recording(pdf, tmp_path, monkeypatch):
    recording = tmp_path / 'run.json'
    run(pdf, RecordingBackend(ScriptedBackend(fakes.claude()), recording))
    monkeypatch.setattr('mardmo_llm.prompts.ROLE', 'Another role.')
    with pytest.raises(BackendError):
        run(pdf, ReplayBackend(recording))


def test_only_allowed_models_and_efforts(pdf):
    with pytest.raises(ValueError, match='not among the allowed models'):
        pipeline.run(pdf, fakes.CATALOG, fakes.Services(), ScriptedBackend(fakes.claude()), fakes.PUBLICATION,
                     model='gpt-x', log=lambda text: None)
    with pytest.raises(ValueError, match='no effort level'):
        pipeline.run(pdf, fakes.CATALOG, fakes.Services(), ScriptedBackend(fakes.claude()), fakes.PUBLICATION,
                     effort='huge', log=lambda text: None)


def test_a_run_needs_the_publication(pdf):
    with pytest.raises(ValueError, match='no identifier'):
        pipeline.run(pdf, fakes.CATALOG, fakes.Services(), ScriptedBackend(fakes.claude()), None, log=lambda text: None)


def test_the_relate_pass_is_given_the_publication_and_the_result_the_system(pdf):
    backend = ScriptedBackend(fakes.claude())
    result = run(pdf, backend)
    assert '"new:doi:10.1000/xyz"' in backend.requests[-1]['messages'][0]['content'][1]['text']
    assert result['system'] == 'a growing population'


def _publication_problems(*items):
    return pipeline._publication_problems({'items': list(items)}, fakes.PUBLICATION)


def test_the_publication_is_the_users_and_links_every_model():
    model, other = {'id': 'm1', 'section': 'Mathematical Model'}, {'id': 'm2', 'section': 'Mathematical Model'}
    own = fakes.document()['items'][-1]
    assert _publication_problems(model, own) == []
    assert _publication_problems(model, other, own) == [
        'item new:doi:10.1000/xyz (Publication): it is not linked to m2. Link every model with the verb that fits '
        '(guide, section 7).']
    [missing] = _publication_problems(model)
    assert missing.startswith('The publication is missing: write the item new:doi:10.1000/xyz')
    [another] = _publication_problems(model, {'id': 'mardi:Q7', 'section': 'Publication'}, own)
    assert another.startswith('mardi:Q7 is another publication than the paper: remove it')


def test_the_paper_itself_may_be_found_as_something_else(pdf):
    '''A search for a model finds the paper's own item too: it stays the publication, and its answers are taken out.'''
    found = {**fakes.PUBLICATION, 'id': 'mardi:Q7'}

    class Services(fakes.Services):
        def search(self, catalog, section, text):
            answer = super().search(catalog, section, text)
            return {**answer, 'items': [*answer['items'], {'id': 'mardi:Q7', 'text': 'Logistic growth'}]}

    def claude(request, number):
        answer = script(request, number)
        for use in answer['content']:
            for item in (use.get('input') or {}).get('items') or []:
                if item.get('section') == 'Publication':
                    item['answers'] = {'Name': 'Logistic growth'}
        return answer
    script = fakes.claude()
    backend = ScriptedBackend(claude)
    result = pipeline.run(pdf, fakes.CATALOG, Services(), backend, found, log=lambda text: None)
    assert result['unresolved'] == []
    [own] = [item for item in result['document']['items'] if item['section'] == 'Publication']
    assert own['id'] == 'mardi:Q7' and 'answers' not in own and own['blocks']
    assert len([request for request in backend.requests if 'Pass "relate"' in str(request['messages'][0])]) == 1


def test_an_item_found_for_another_section_is_sent_back():
    toolbox = Toolbox(fakes.Services(), fakes.CATALOG)
    toolbox.run('search', {'section': 'Quantity', 'text': 'time'})
    toolbox.seen.add('mardi:Q5')                    # only referred to by an item: its section is not known
    judge = pipeline._document_problems(fakes.Services(), fakes.SCHEMA, toolbox, fakes.TRANSCRIPT, fakes.PUBLICATION)
    document = fakes.document()
    assert judge({'document': document, 'claims': []}) == []
    document['items'] += [{'id': 'mardi:Q5', 'section': 'Quantity'}]
    document['items'][2]['section'] = 'Mathematical Model'
    problems = judge({'document': document, 'claims': []})
    assert f'{fakes.TIME} was found as Quantity, not as Mathematical Model: use it in that section, or search for an ' \
        'item of the section Mathematical Model.' in problems
    assert not [problem for problem in problems if problem.startswith('mardi:Q5')]


def test_the_summary(pdf):
    text = pipeline.summary(run(pdf, ScriptedBackend(fakes.claude())))
    assert text.splitlines()[0] == '7 items, 2 claims (1 stated, 1 of them verified)'
    assert json.dumps(text)


def test_the_result_says_which_code_made_it(pdf):
    made = run(pdf, ScriptedBackend(fakes.claude()))['code']
    assert made['mardmo_llm'] == mardmo_llm.__version__
    assert made['schema'] == version.fingerprint(fakes.SCHEMA)
    assert set(made) == {'mardmo_llm', 'commit', 'modified', 'mardmo', 'anthropic', 'schema'}
