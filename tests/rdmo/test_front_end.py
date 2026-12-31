'''The front end in RDMO: "Paper (PDF)" under "Export / Import", the run's page, the handoff to MaRDMO's import.

Claude is scripted and the pipeline uses the stand-in services, so a run
needs no key; the handoff gets a real documentation of the model catalog
(white_2006 of the benchmark) as the run's result.
'''
import json
import re
from pathlib import Path

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import translation
from MaRDMO.documents import import_key
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from mardmo_llm import checks, jobs, paper, pipeline, runs
from mardmo_llm.backends import ScriptedBackend

from .. import fakes

API = '/api/v1/projects/projects'
PDF = fakes.pdf('Logistic growth of populations\nA. Author', 'The population grows.')
DOI = 'doi:10.1000/xyz'
WHITE = Path(__file__).parents[2] / 'benchmark' / 'truth' / 'white_2006.json'

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    from MaRDMO.exchange import preview
    monkeypatch.setattr(jobs, 'make_backend', lambda config: ScriptedBackend(fakes.claude()))
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: 'Logistic growth of populations')
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})     # MaRDMO's summary asks no portal


def address(project, key='mardmo-llm-paper'):
    '''The import's step of RDMO's export and import area (RDMO 3's API: GET render, POST submit).'''
    return f'{API}/{project.pk}/imports/{key}/'


def html(response):
    '''The HTML of the import's step (RDMO's API answers {"html": …}), or of a page.'''
    if response.get('Content-Type', '').startswith('application/json'):
        return response.json().get('html', '')
    return response.content.decode()


def going_on(response):
    '''The page the import goes on to (RDMO's API answers {"redirect_url": …}).'''
    assert response.status_code == 200, response.content[:2000]
    return response.json()['redirect_url']


def page(run):
    return reverse('mardmo_llm:run', kwargs={'project_id': run.project_id, 'run_id': run.id})


def upload(client, project, data=PDF, **fields):
    '''The paper chosen in the form of the import's step, with its identifier.'''
    return client.post(address(project), {'step': 'upload', 'identifier': DOI, 'uploaded_file': SimpleUploadedFile(
        'logistic.pdf', data, content_type='application/pdf'), **fields})


def dropped(client, project, data=PDF, name='paper.pdf'):
    '''The paper dropped on RDMO's upload of the export and import area.'''
    return client.post(f'{API}/{project.pk}/imports/',
                       {'uploaded_file': SimpleUploadedFile(name, data, content_type='application/pdf')})


def answer(project):
    Value.objects.create(project=project, attribute=Attribute.objects.first(), text='an answer')


def started(client, project):
    upload(client, project)
    return client.post(address(project), {'step': 'start'})


MODEL = 'user:d5953f06-0c6f-53d7-b8ff-9c6f4f665212'
CLAIMS = [
    {'item': MODEL, 'key': 'Description', 'basis': 'stated', 'reason': None, 'verified': False,
     'evidence': {'page': 3, 'locator': 'Section 2.2', 'quote': 'each compartment is a stage of the career'}},
    {'item': MODEL, 'key': 'Properties', 'basis': 'inferred', 'evidence': None, 'verified': False,
     'reason': 'The equations are ordinary differential equations in time.'},
    {'item': 'wikidata:Q3378593', 'key': 'Name', 'basis': 'external', 'evidence': None, 'verified': False,
     'reason': 'Taken from the Wikidata item.'},
]


def with_white(run):
    '''*run* with a documentation of the model catalog as its result, as a real run would leave it.'''
    result = run.result()
    result['document'] = json.loads(WHITE.read_text(encoding='utf-8'))
    result['claims'] = CLAIMS
    result['unresolved'] = ['m1: the definition of r is not linked']
    run.write_result(result)


def test_the_form_asks_for_the_paper_and_the_model(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    response = client.get(address(project))
    assert response.status_code == 200
    text = html(response)
    assert 'enctype="multipart/form-data"' in text and 'name="uploaded_file"' in text
    assert 'name="identifier"' in text and 'arxiv:2301.01234' in text and 'cannot be imported' in text
    assert 'accept=".pdf,application/pdf"' in text and 'class="form-control"' in text
    assert '<option value="claude-sonnet-5-5">' in text           # two models: the user chooses
    assert '<option value="claude-opus-5-5" selected>' in text    # the default first
    assert '{#' not in text and '<script' not in text             # no template comment, no script


def test_a_site_with_one_model_asks_for_none(client, ada, make_project, settings):
    settings.MARDMO_LLM = {**settings.MARDMO_LLM, 'models': ['claude-opus-5-5'], 'default': 'claude-opus-5-5'}
    project = make_project(ada)
    client.force_login(ada)
    text = html(client.get(address(project)))
    assert 'name="uploaded_file"' in text and 'name="model"' not in text
    assert 'It is read by claude-opus-5-5' in html(upload(client, project))


@pytest.mark.parametrize('case', ['catalog', 'answers'])
def test_the_form_refuses_projects_a_paper_cannot_go_into(client, ada, make_project, case):
    project = make_project(ada, 'mardmo-algorithm-catalog' if case == 'catalog' else 'mardmo-model-catalog')
    if case == 'answers':
        answer(project)
    client.force_login(ada)
    text = html(client.get(address(project)))
    expected = 'model catalog' if case == 'catalog' else 'has answers already'
    assert expected in text and 'name="uploaded_file"' not in text


def test_only_who_may_import_sees_the_form(client, ada, make_project, django_user_model):
    project = make_project(ada)
    client.force_login(django_user_model.objects.create_user('eve'))
    assert client.get(address(project)).status_code in (403, 404)


def test_the_upload_shows_the_estimate_and_the_provider(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    response = upload(client, project, model='claude-sonnet-5-5')
    text = html(response)
    assert '"logistic.pdf" has 2 pages.' in text and 'claude-sonnet-5-5' in text
    assert 'Cost (estimated)' in text and '$' in text
    assert 'sent to Anthropic (Claude API)' in text
    # the notice that a language model reads the paper, in the yellow box, its last sentence in bold
    assert re.search(r'<div class="alert alert-warning">\s*The paper is read by a language model.*?'
                     r'A language model can make mistakes\.\s*'
                     r'<strong>Check the result before exporting it to the MaRDI Portal!</strong>', text, re.S)
    assert runs.every() == []                               # nothing starts before "Start"


def test_a_file_that_is_no_pdf_is_refused(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    text = html(upload(client, project, data=b'{"format": "x"}'))
    assert 'The file is no PDF.' in text


def test_a_free_endpoint_shows_its_costs_as_not_charged(client, ada, make_project, settings):
    settings.MARDMO_LLM = {**settings.MARDMO_LLM, 'charged': False}
    project = make_project(ada)
    client.force_login(ada)
    assert 'estimated, not charged' in html(upload(client, project))


def test_start_runs_the_paper_and_leads_to_its_page(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    response = started(client, project)
    [run] = runs.every()
    assert going_on(response) == page(run)                  # "Start" goes on to the run's page
    assert run.status == runs.DONE and run.state['file_name'] == 'logistic.pdf'
    assert run.state['model'] == 'claude-opus-5-5'
    assert len(mail.outbox) == 1 and page(run) in mail.outbox[0].body
    # "Paper (PDF)" under "Export / Import" leads back to the run
    assert going_on(client.get(address(project))) == page(run)
    assert 'mardmo_llm_upload' not in client.session        # the paper is gone with the start


def test_the_page_of_a_done_run_hands_the_result_to_marmdos_import(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    with_white(run)
    text = client.get(page(run)).content.decode()
    assert 'Show summary' in text and '<table' not in text           # what it holds: MaRDMO's summary
    assert re.search(r'Show summary</button>\s*<button[^>]*>Discard</button>\s*</form>', text)
    assert f'<a href="{reverse("project", args=[project.id])}">Back to the project</a>' in text
    assert 'the definition of r is not linked' in text
    # the counts one per line: items, statements and how they were found
    assert 'The paper documents:' in text
    assert re.search(r'<li>21 items\s*<ul>\s*<li>15 new</li>\s*<li>5 from the MaRDI Portal</li>\s*'
                     r'<li>1 from Wikidata</li>', text)
    assert re.search(r'<li>\d+ statements?\s*<ul>', text)
    assert re.search(r"<li>\d+ found in the paper's text</li>", text.replace('&#x27;', "'"))
    response = client.post(page(run), {'action': 'import', 'project': project.id})
    # MaRDMO's import page shows the summary (and again after a change of the page's language)
    summary = reverse('project_import', args=[project.id, 'mardmo-document'])
    assert response.status_code == 302 and response.url == summary
    text = html(client.get(address(project, 'mardmo-document')))
    # what the import left open (the notice about the language model is on the upload page only)
    assert 'Left open by the import of the paper: m1: the definition of r is not linked' in text
    assert 'language model' not in text
    assert client.session['mardmo_import']['project'] == project.id
    # the claims are shown at their items: the quote not found, the inferred properties; external ones not
    assert 'What the document holds' in text and 'opiate-using career ODE model' in text
    assert 'mardmo-statement--not-found' in text and 'each compartment is a stage of the career' in text
    assert 'mardmo-statement--inferred' in text and 'ordinary differential equations in time' in text
    assert 'Taken from the Wikidata item' not in text
    run.reload()
    assert run.state['handed_over'] == project.id


def test_a_paper_without_a_model_of_a_system_is_said(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    with_white(run)
    notice = 'found no model of a real system'
    assert notice not in html(client.get(page(run)))
    run.write_result({**run.result(), 'system': ''})
    assert notice in html(client.get(page(run)))
    assert 'kein Modell eines realen Systems' in html(client.get(page(run), HTTP_ACCEPT_LANGUAGE='de'))
    client.post(page(run), {'action': 'import', 'project': project.id})
    assert notice in html(client.get(address(project, 'mardmo-document')))


def test_the_claims_are_the_provenance_of_the_document():
    from mardmo_llm import __version__
    from mardmo_llm.views import provenance
    rows = [
        {'item': MODEL, 'key': 'model-to-formulation #2', 'basis': 'inferred', 'evidence': None, 'verified': False,
         'reason': 'Eq. (1) governs the model.'},
        # MaRDMO would refuse these: a stated claim without evidence, a quote too long
        {'item': MODEL, 'key': 'Name', 'basis': 'stated', 'evidence': None, 'reason': None, 'verified': False},
        {'item': MODEL, 'key': 'Name', 'basis': 'stated', 'reason': None, 'verified': True,
         'evidence': {'page': 1, 'locator': 'Abstract', 'quote': 'x' * 301}},
    ]
    block = provenance({'claims': CLAIMS + rows, 'model': 'claude-x', 'guide': '0.5.1'},
                       {'model': 'claude-x', 'finished': '2026-12-24T10:00:00+00:00'})
    assert block == {
        'producer': {'name': 'mardmo-llm', 'version': __version__, 'model': 'claude-x', 'guide': '0.5.1'},
        'date': '2026-12-24T10:00:00+00:00',
        'claims': [
            {'item': MODEL, 'key': 'Description', 'basis': 'stated', 'verified': False,
             'evidence': {'page': 3, 'locator': 'Section 2.2', 'quote': 'each compartment is a stage of the career'}},
            {'item': MODEL, 'key': 'Properties', 'basis': 'inferred', 'verified': False,
             'reason': 'The equations are ordinary differential equations in time.'},
            {'item': 'wikidata:Q3378593', 'key': 'Name', 'basis': 'external', 'verified': False,
             'reason': 'Taken from the Wikidata item.'},
            {'item': MODEL, 'key': 'model-to-formulation', 'row': 2, 'basis': 'inferred', 'verified': False,
             'reason': 'Eq. (1) governs the model.'},
        ]}
    # Without a finished run there is no date
    assert 'date' not in provenance({'claims': []}, {})


def test_a_result_not_handed_over_stays_reachable_when_the_user_answers(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    answer(project)                                     # typed in by the user, nothing imported
    assert going_on(client.get(address(project))) == page(run)
    text = client.get(page(run)).content.decode()
    assert 'no other empty project' in text and reverse('projects') in text
    # once handed over, answers mean: imported
    other = make_project(ada, title='Second try')
    client.post(page(run), {'action': 'import', 'project': other.id})
    assert 'has answers already' in html(client.get(address(project)))


def test_the_estimate_is_shown_again_after_a_change_of_language(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    upload(client, project)
    text = html(client.get(address(project)))                  # RDMO's language switch reloads the page
    assert '"logistic.pdf" has 2 pages.' in text and 'name="uploaded_file"' not in text
    assert client.post(address(project), {'cancel': 'cancel'}).json() == {'cancel': True}
    assert 'mardmo_llm_upload' not in client.session
    assert 'name="uploaded_file"' in html(client.get(address(project)))


def test_the_model_can_be_changed_on_the_estimate(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    text = html(upload(client, project))
    assert '<option value="claude-opus-5-5" selected>' in text and 'name="step" value="model"' in text
    text = html(client.post(address(project), {'step': 'model', 'model': 'claude-sonnet-5-5'}))
    assert 'It is read by claude-sonnet-5-5' in text
    # a model the site does not offer is not taken
    text = html(client.post(address(project), {'step': 'model', 'model': 'gpt-x'}))
    assert 'It is read by claude-sonnet-5-5' in text
    going_on(client.post(address(project), {'step': 'start'}))
    [run] = runs.every()
    assert run.state['model'] == 'claude-sonnet-5-5'


def test_the_language_model_is_talked_to_in_english(client, ada, make_project, monkeypatch):
    languages, run = [], pipeline.run

    def recording(*args, **kwargs):
        languages.append(translation.get_language())
        return run(*args, **kwargs)
    monkeypatch.setattr(jobs.pipeline, 'run', recording)
    project = make_project(ada)
    client.force_login(ada)
    with translation.override('de'):
        upload(client, project)
        client.post(address(project), {'step': 'start'}, HTTP_ACCEPT_LANGUAGE='de')
    [started_run] = runs.every()
    assert languages == ['en'] and started_run.state['language'] == 'de'


def test_a_result_goes_into_another_empty_project_when_its_own_got_answers(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    with_white(run)
    answer(project)
    other = make_project(ada, title='Second try')
    make_project(ada, 'mardmo-algorithm-catalog', title='An algorithm')
    text = client.get(page(run)).content.decode()
    assert 'The project has answers now' in text
    assert f'<option value="{other.pk}">Second try</option>' in text and 'An algorithm' not in text
    response = client.post(page(run), {'action': 'import', 'project': other.id})
    # the summary imports into the other project
    assert response.status_code == 302 and response.url == reverse('project_import', args=[other.id, import_key()])
    assert client.session['mardmo_import']['project'] == other.id
    # the project itself offers a new import again
    assert 'has answers already' in html(client.get(address(project)))


def test_cancel_continue_and_discard_on_the_page(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    run = runs.create(project.id, project.title, ada.pk, PDF, 'mardmo-model-catalog', 'claude-opus-5-5', 'high',
                      'en', 'logistic.pdf')
    run.update(dispatched=True)                 # handed to django-q (one waiting in the add-on's queue ends at once)
    assert 'Cancel the import' in client.get(page(run)).content.decode()
    client.post(page(run), {'action': 'cancel'})
    assert run.status == runs.CANCELLING
    jobs.execute(run.project_id, run.id)
    assert 'was cancelled' in client.get(page(run)).content.decode()

    failed = runs.create(project.id, project.title, ada.pk, PDF, 'mardmo-model-catalog', 'claude-opus-5-5',
                         'high', 'en', 'logistic.pdf', fakes.PUBLICATION)
    failed.update(status=runs.FAILED, error='BackendError: the connection broke off')
    text = client.get(page(failed)).content.decode()
    assert 'the connection broke off' in text and 'Continue' in text
    client.post(page(failed), {'action': 'continue'})       # django-q in sync: it runs at once
    failed.reload()
    assert failed.status == runs.DONE

    response = client.post(page(failed), {'action': 'discard'})
    assert response.status_code == 302 and runs.get(project.id, failed.id) is None


def test_the_page_is_only_for_who_started_the_run(client, ada, make_project, django_user_model):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    client.force_login(django_user_model.objects.create_user('eve'))
    assert client.get(page(run)).status_code == 404
    client.logout()
    assert client.get(page(run)).status_code == 302


def test_one_run_at_a_time_is_said_on_the_page(client, ada, make_project):
    project, other = make_project(ada), make_project(ada, title='Second try')
    runs.create(other.id, other.title, ada.pk, PDF, 'mardmo-model-catalog', 'claude-opus-5-5', 'high', 'en')
    client.force_login(ada)
    assert 'You have a paper in progress already' in html(started(client, project))


def test_rdmos_own_upload_takes_no_pdf(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    response = dropped(client, project)
    assert response.status_code == 400 and 'cannot be imported' in response.content.decode()
    assert 'mardmo_llm_upload' not in client.session and runs.every() == []


@pytest.mark.parametrize('typed, scheme, identifier', [
    ('doi:10.1007/BF01386390', 'doi', '10.1007/BF01386390'),
    ('https://doi.org/10.1007/BF01386390', 'doi', '10.1007/BF01386390'),
    ('10.1007/BF01386390', 'doi', '10.1007/BF01386390'),
    ('arXiv:2301.01234v2', 'arxiv', '2301.01234'),
    ('doi:10.48550/arXiv.2301.01234', 'arxiv', '2301.01234'),
    ('zbmath:Zbl 0092.16002', 'zbmath', '0092.16002'),
    ('zenodo:10720944', 'doi', '10.5281/zenodo.10720944'),
])
def test_the_identifier_is_kept_with_the_run(client, ada, make_project, typed, scheme, identifier):
    project = make_project(ada)
    client.force_login(ada)
    text = html(upload(client, project, identifier=typed))
    assert 'Logistic growth of populations' in text and f'{scheme}:{identifier}' in text
    assert 'name="confirmed"' not in text                   # the title is on the PDF's first page
    going_on(client.post(address(project), {'step': 'start'}))
    [run] = runs.every()
    assert (run.state['publication']['scheme'], run.state['publication']['identifier']) == (scheme, identifier)
    [publication] = [item for item in run.result()['document']['items'] if item['section'] == 'Publication']
    assert publication['id'] == f'new:{scheme}:{identifier}'


@pytest.mark.parametrize('typed, message', [
    ('', 'required'),
    ('Logistic growth', 'with its prefix'),
    ('doi:logistic', '10.XXXX/suffix'),
    ('arxiv:10.1007/BF01386390', 'type doi:10.1007/'),
    ('zenodo:abc', 'must be a number'),
])
def test_a_wrong_identifier_is_refused_with_mardmos_message(client, ada, make_project, typed, message):
    project = make_project(ada)
    client.force_login(ada)
    text = html(upload(client, project, identifier=typed))
    assert message in text and 'invalid-feedback' in text and 'name="uploaded_file"' in text
    assert 'mardmo_llm_upload' not in client.session


def test_another_paper_must_be_confirmed(client, ada, make_project, monkeypatch):
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: 'Heroin epidemics and ODE modelling')
    project = make_project(ada)
    client.force_login(ada)
    text = html(upload(client, project))
    assert 'Heroin epidemics' in text and 'Is it the right paper?' in text and 'name="confirmed"' in text
    text = html(client.post(address(project), {'step': 'start'}))
    assert 'Confirm this, or change the identifier.' in text and runs.every() == []
    going_on(client.post(address(project), {'step': 'start', 'confirmed': 'yes'}))
    assert len(runs.every()) == 1


def test_the_identifier_can_be_changed_on_the_estimate(client, ada, make_project, monkeypatch):
    titles = {'10.1000/xyz': 'Heroin epidemics', '10.1000/right': 'Logistic growth of populations'}
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: titles[identifier])
    project = make_project(ada)
    client.force_login(ada)
    assert 'name="confirmed"' in html(upload(client, project))
    text = html(client.post(address(project), {'step': 'identifier', 'identifier': 'nonsense'}))
    assert 'with its prefix' in text and 'value="nonsense"' in text and 'Heroin epidemics' in text
    text = html(client.post(address(project), {'step': 'identifier', 'identifier': 'doi:10.1000/right'}))
    assert 'name="confirmed"' not in text and 'Heroin epidemics' not in text
    going_on(client.post(address(project), {'step': 'start'}))
    [run] = runs.every()
    assert run.state['publication']['identifier'] == '10.1000/right'


def test_an_unreachable_portal_does_not_stop_the_import(client, ada, make_project, monkeypatch):
    class Unreachable(fakes.Services):
        def search(self, catalog, section, text):
            if section == 'Publication':
                return {'items': [{'id': f'new:{text}', 'label': text, 'description': '', 'source': 'new'}],
                        'failed': ['mardi']}
            return super().search(catalog, section, text)
    monkeypatch.setattr(jobs, 'services', Unreachable)
    project = make_project(ada)
    client.force_login(ada)
    assert 'did not answer' in html(upload(client, project))
    going_on(client.post(address(project), {'step': 'start'}))
    [run] = runs.every()
    assert run.status == runs.DONE and run.result()['document']['items'][-1]['id'] == 'new:doi:10.1000/xyz'


def test_the_new_texts_are_german_too(client, ada, make_project, monkeypatch):
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: '')
    project = make_project(ada)
    client.force_login(ada)
    german = {'HTTP_ACCEPT_LANGUAGE': 'de'}
    assert 'Kennung des Papers' in html(client.get(address(project), **german))
    with translation.override('de'):
        upload(client, project)
    text = html(client.get(address(project), **german))
    assert 'Titel unbekannt' in text and 'Es wurde kein Titel' in text


def test_the_checks_name_what_a_site_misses(settings, monkeypatch):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    found = {warning.id for warning in checks.check_site(None)}
    assert found == {'mardmo_llm.W002'}                     # the tests' settings miss only the key
    settings.Q_CLUSTER = {'name': 'site', 'retry': 600}
    settings.PROJECT_IMPORTS = {'mardmo-document': 'MaRDMO.documents.DocumentImport'}
    settings.MARDMO_LLM = {'transcribe': 'pages', 'replay': '/a/recording.json'}
    monkeypatch.setattr(checks.shutil, 'which', lambda name: None)
    assert {warning.id for warning in checks.check_site(None)} == {'mardmo_llm.W004', 'mardmo_llm.W005',
                                                                  'mardmo_llm.W007'}
    # RDMO 2's list of imports: a warning, not a crash, so that the commands still run there
    settings.PROJECT_IMPORTS = [('xml', 'RDMO XML', 'rdmo.projects.imports.RDMOXMLImport')]
    assert 'mardmo_llm.W010' in {warning.id for warning in checks.check_site(None)}
    # without django-q no run starts: an error, not a warning
    del settings.Q_CLUSTER
    [error] = [found for found in checks.check_site(None) if found.id == 'mardmo_llm.E001']
    assert error.is_serious() and 'qcluster' in error.hint


def with_review(run):
    '''*run* with a review: a quantity and a formula to remove, a formula and a quantity to change.'''
    with_white(run)
    result = run.result()
    items = result['document']['items']
    formulas = [item for item in items if (item.get('answers') or {}).get('Formula')]
    gone, changed = formulas[0], formulas[1]
    quantity = next(item for item in items if item['section'] == 'Quantity' and item.get('answers'))
    base = {'page': 3, 'place': None, 'reason': 'the sign of $x_1$ differs',
            'current': changed['answers']['Formula'][0], 'missing': []}
    result['review'] = {
        'passes': 3, 'requests': 9, 'unanswered': 0,
        'removed': [{'id': gone['id'], 'question': 'D1', 'into': None, 'quote': 'the <equilibrium>', 'verified': False,
                     'page': 4, 'reason': 'It is a result of the analysis.'}],
        'suggestions': [
            {**base, 'key': 'formula-1', 'kind': 'formula', 'id': changed['id'], 'verdict': 'misprint',
             'proposed': 'a = b < c', 'change': {'Formula': ['a = b < c']}},
            {**base, 'key': 'quantity-1', 'kind': 'quantity', 'id': quantity['id'], 'verdict': 'wrong meaning',
             'proposed': 'the rate per year', 'change': None}]}
    run.write_result(result)
    return gone, changed, quantity


def test_what_the_review_removed_can_be_restored(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    gone, __, __ = with_review(run)
    text = html(client.get(page(run)))
    assert 'Removed by the review' in text and gone['answers']['Name'] in text
    assert 'the &lt;equilibrium&gt;' in text and '<equilibrium>' not in text
    assert 'value="restore:D1-4"' in text and '21 items' not in text
    response = client.post(page(run), {'action': 'restore:D1-4'})
    assert response.status_code == 302 and response.url == f'{page(run)}#review-D1-4'
    text = html(client.get(page(run)))
    assert 'value="remove:D1-4"' in text and re.search(r'<li>21 items', text)
    client.post(page(run), {'action': 'restore:D9-9'})                  # no group: nothing is kept
    run.reload()
    assert run.state['review'] == {'restored': ['D1-4'], 'suggestions': {}}
    client.post(page(run), {'action': 'remove:D1-4'})
    run.reload()
    assert run.state['review']['restored'] == []


def test_a_suggestion_of_the_review_is_accepted_or_rejected(client, ada, make_project, monkeypatch):
    from MaRDMO import documents
    offered = []
    real = documents.offer
    monkeypatch.setattr(documents, 'offer', lambda request, project, document, *args, **kwargs: (
        offered.append(document), real(request, project, document, *args, **kwargs))[1])
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    gone, changed, quantity = with_review(run)
    text = html(client.get(page(run)))
    assert r'the sign of \(x_1\) differs' in text and '$x_1$' not in text
    assert 'the paper seems to have a misprint' in text and 'a = b &lt; c' in text and 'MathJax' in text
    client.post(page(run), {'action': 'accept:formula-1'})
    assert 'accepted' in html(client.get(page(run)))
    client.post(page(run), {'action': 'reject:formula-1'})
    client.post(page(run), {'action': 'undo:formula-1'})
    client.post(page(run), {'action': 'accept:formula-1'})
    client.post(page(run), {'action': 'accept:quantity-1'})
    response = client.post(page(run), {'action': 'import', 'project': project.id})
    assert response.status_code == 302
    [document] = offered
    items = {item['id']: item for item in document['items']}
    assert gone['id'] not in items and items[changed['id']]['answers']['Formula'] == ['a = b < c']
    text = html(client.get(address(project, 'mardmo-document')))
    assert f'To change after the import: {quantity["answers"]["Name"]}: the rate per year' in text


def test_the_page_of_the_review_is_german_too(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    with_review(run)
    text = html(client.get(page(run), HTTP_ACCEPT_LANGUAGE='de'))
    for part in ('Durch die Prüfung entfernt', 'Wiederherstellen', 'Seite 4', 'Vorschläge der Prüfung', 'Annehmen',
                 'Druckfehler', 'im Text des Papers nicht gefunden'):
        assert part in text
    for part in ('Restore', 'Accept', 'Suggested', 'page 4'):
        assert part not in text


def test_a_run_without_a_review_shows_none(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    text = html(client.get(page(run)))
    assert 'review' not in text and 'MathJax' not in text
