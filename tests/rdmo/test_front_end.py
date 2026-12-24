'''The front end in RDMO: "Paper (PDF)" under "Import values", the run's page, the handoff to MaRDMO's import.

Claude is scripted and the pipeline uses the stand-in services, so a run
needs no key; the handoff gets a real documentation of the model catalog
(white_2006 of the benchmark) as the run's result.
'''
import json
import re
from pathlib import Path

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import translation
from MaRDMO.documents import import_key
from rdmo.domain.models import Attribute
from rdmo.projects.models import Value

from mardmo_llm import checks, jobs, pipeline, runs
from mardmo_llm.backends import ScriptedBackend
from mardmo_llm.imports import PaperImport

from .. import fakes

PDF = b'%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n2 0 obj << /Type /Page >> endobj\n'
WHITE = Path(__file__).parents[2] / 'benchmark' / 'truth' / 'white_2006.json'

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    from MaRDMO.exchange import preview
    monkeypatch.setattr(jobs, 'make_backend', lambda config: ScriptedBackend(fakes.claude()))
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})     # MaRDMO's summary asks no portal


def address(project):
    return reverse('project_update_import', kwargs={'pk': project.id, 'format': 'mardmo-llm-paper'})


def page(run):
    return reverse('mardmo_llm:run', kwargs={'project_id': run.project_id, 'run_id': run.id})


def upload(client, project, data=PDF, **fields):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return client.post(address(project), {'step': 'upload', 'uploaded_file': SimpleUploadedFile(
        'logistic.pdf', data, content_type='application/pdf'), **fields})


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
    text = response.content.decode()
    assert 'Import from a paper (PDF)' in text and 'name="uploaded_file"' in text
    assert 'claude-sonnet-5-5' in text                     # two models: the user chooses
    # the button of the file field is the page's, not the browser's (which speaks the browser's language)
    assert 'class="mardmo-llm-file"' in text and 'Choose a PDF' in text and 'No file chosen' in text
    assert re.search(r'<button type="button" class="btn mardmo-llm-file__choose"[^>]*>Choose a PDF</button>', text)
    # its label is for screen readers only (the button says it); no template comment leaks into the page
    assert '.field-uploaded_file > .control-label { position: absolute;' in text and '{#' not in text
    # the notice that a language model reads the paper, in the yellow box, its last sentence in bold
    assert re.search(r'<div class="alert alert-warning">\s*The paper is read by a language model.*?'
                     r'A language model can make mistakes\.\s*'
                     r'<strong>Check the result before exporting it to the MaRDI Portal!</strong>', text, re.S)


@pytest.mark.parametrize('case', ['catalog', 'answers'])
def test_the_form_refuses_projects_a_paper_cannot_go_into(client, ada, make_project, case):
    project = make_project(ada, 'mardmo-algorithm-catalog' if case == 'catalog' else 'mardmo-model-catalog')
    if case == 'answers':
        answer(project)
    client.force_login(ada)
    text = client.get(address(project)).content.decode()
    expected = 'model catalog' if case == 'catalog' else 'has answers already'
    assert expected in text and 'name="uploaded_file"' not in text


def test_only_who_may_import_sees_the_form(client, ada, make_project, django_user_model):
    project = make_project(ada)
    client.force_login(django_user_model.objects.create_user('eve'))
    assert client.get(address(project)).status_code == 403


def test_the_upload_shows_the_estimate_and_the_provider(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    response = upload(client, project, model='claude-sonnet-5-5')
    text = response.content.decode()
    assert '"logistic.pdf" has 2 pages.' in text and 'claude-sonnet-5-5' in text
    assert 'Cost (estimated)' in text and '$' in text
    assert 'sent to Anthropic (Claude API)' in text
    assert runs.every() == []                               # nothing starts before "Start"


def test_a_file_that_is_no_pdf_is_refused(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    text = upload(client, project, data=b'{"format": "x"}').content.decode()
    assert 'The file is no PDF.' in text


def test_a_free_endpoint_shows_its_costs_as_not_charged(client, ada, make_project, settings):
    settings.MARDMO_LLM = {**settings.MARDMO_LLM, 'charged': False}
    project = make_project(ada)
    client.force_login(ada)
    assert 'estimated, not charged' in upload(client, project).content.decode()


def test_start_runs_the_paper_and_leads_to_its_page(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    text = started(client, project).content.decode()
    assert 'We will send you an email' in text
    [run] = runs.every()
    # one button, to the run's page; back to the project is RDMO's navigation bar
    assert f'<a href="{page(run)}" class="btn btn-primary">Show the import</a>' in text
    assert 'Back to the project' not in text and 'Back to project' in text
    assert run.status == runs.DONE and run.state['file_name'] == 'logistic.pdf'
    assert run.state['model'] == 'claude-opus-5-5'
    assert len(mail.outbox) == 1 and page(run) in mail.outbox[0].body
    # "Import values" → "Paper (PDF)" leads back to the run
    response = client.get(address(project))
    assert response.status_code == 302 and response.url == page(run)


def test_the_page_of_a_done_run_hands_the_result_to_marmdos_import(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    started(client, project)
    [run] = runs.every()
    with_white(run)
    text = client.get(page(run)).content.decode()
    assert 'Show summary' in text and '<table' not in text           # what it holds: MaRDMO's summary
    # no button back to the project: RDMO's navigation bar has "Back to project"
    assert re.search(r'Show summary</button>\s*<button[^>]*>Discard</button>\s*</form>', text)
    assert 'Back to the project' not in text and 'Back to project' in text
    assert 'the definition of r is not linked' in text
    # the counts one per line: items, statements and how they were found
    assert 'The paper documents:' in text
    assert re.search(r'<li>21 items\s*<ul>\s*<li>15 new</li>\s*<li>5 from the MaRDI Portal</li>\s*'
                     r'<li>1 from Wikidata</li>', text)
    assert re.search(r'<li>\d+ statements?\s*<ul>', text)
    assert re.search(r"<li>\d+ found in the paper's text</li>", text.replace('&#x27;', "'"))
    response = client.post(page(run), {'action': 'import', 'project': project.id})
    # MaRDMO's import page shows the summary (and again after a change of the page's language)
    summary = reverse('project_update_import', kwargs={'pk': project.id, 'format': 'mardmo-document'})
    assert response.status_code == 302 and response.url == summary
    text = client.get(summary).content.decode()
    # what the import left open (the notice about the language model is on the upload page only)
    assert 'Left open by the import of the paper: m1: the definition of r is not linked' in text
    assert 'language model' not in text
    assert reverse('project_update_import', kwargs={'pk': project.id, 'format': 'mardmo-document'}) in text
    assert client.session['mardmo_import']['project'] == project.id
    # the claims are shown at their items: the quote not found, the inferred properties; external ones not
    assert 'What the document holds' in text and 'opiate-using career ODE model' in text
    assert 'mardmo-statement--not-found' in text and 'each compartment is a stage of the career' in text
    assert 'mardmo-statement--inferred' in text and 'ordinary differential equations in time' in text
    assert 'Taken from the Wikidata item' not in text
    run.reload()
    assert run.state['handed_over'] == project.id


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
    block = provenance({'claims': CLAIMS + rows, 'model': 'claude-x', 'guide': '0.5.0'},
                       {'model': 'claude-x', 'finished': '2026-12-24T10:00:00+00:00'})
    assert block == {
        'producer': {'name': 'mardmo-llm', 'version': __version__, 'model': 'claude-x', 'guide': '0.5.0'},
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
    response = client.get(address(project))
    assert response.status_code == 302 and response.url == page(run)
    text = client.get(page(run)).content.decode()
    assert 'no other empty project' in text and reverse('project_create') in text
    # once handed over, answers mean: imported
    other = make_project(ada, title='Second try')
    client.post(page(run), {'action': 'import', 'project': other.id})
    assert 'has answers already' in client.get(address(project)).content.decode()


def test_the_estimate_is_shown_again_after_a_change_of_language(client, ada, make_project):
    project = make_project(ada)
    client.force_login(ada)
    upload(client, project)
    text = client.get(address(project)).content.decode()       # RDMO's language switch reloads the page
    assert '"logistic.pdf" has 2 pages.' in text and 'name="uploaded_file"' not in text
    client.post(address(project), {'cancel': 'Cancel'})
    assert 'name="uploaded_file"' in client.get(address(project)).content.decode()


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
    response = client.post(page(run), {'action': 'import', 'project': other.id}, follow=True)
    # the summary imports into the other project
    action = reverse('project_update_import', kwargs={'pk': other.id, 'format': import_key()})
    assert f'action="{action}"' in response.content.decode()
    # the project itself offers a new import again
    assert 'has answers already' in client.get(address(project)).content.decode()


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
                         'high', 'en', 'logistic.pdf')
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
    assert 'You have a paper in progress already' in started(client, project).content.decode()


def test_rdmos_own_upload_of_a_pdf_says_the_way_in(tmp_path, rf, ada, make_project):
    plugin = PaperImport('mardmo-llm-paper', 'Paper (PDF)', 'mardmo_llm.imports.PaperImport')
    plugin.file_name = str(tmp_path / 'paper.pdf')
    Path(plugin.file_name).write_bytes(PDF)
    assert plugin.check()
    with pytest.raises(ValidationError, match='Paper \\(PDF\\)'):
        plugin.process()


def test_the_checks_name_what_a_site_misses(settings, monkeypatch):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    found = {warning.id for warning in checks.check_site(None)}
    assert found == {'mardmo_llm.W002'}                     # the tests' settings miss only the key
    settings.Q_CLUSTER = {'name': 'site', 'retry': 600}
    settings.PROJECT_IMPORTS_LIST = ['mardmo-document']
    settings.MARDMO_LLM = {'transcribe': 'pages', 'replay': '/a/recording.json'}
    monkeypatch.setattr(checks.shutil, 'which', lambda name: None)
    assert {warning.id for warning in checks.check_site(None)} == {'mardmo_llm.W004', 'mardmo_llm.W005',
                                                                  'mardmo_llm.W008'}
    # without django-q no run starts: an error, not a warning
    del settings.Q_CLUSTER
    [error] = [found for found in checks.check_site(None) if found.id == 'mardmo_llm.E001']
    assert error.is_serious() and 'qcluster' in error.hint
