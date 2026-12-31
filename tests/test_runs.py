'''Runs started in RDMO: queued, run, continued after a failure or an interruption, cancelled; email and page.

django-q runs in sync mode, Claude is scripted and MaRDMO's services are
stand-ins: no RDMO, no key, no qcluster.
'''
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core import mail
from django.utils import timezone

from mardmo_llm import jobs, runs
from mardmo_llm.backends import BackendError, Cancelled, ResumingBackend, ScriptedBackend

from . import fakes

PDF = b'%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n'
REQUESTS = 5
'''Requests of a whole run of the scripted Claude (see test_pipeline).'''

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def storage(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / 'media')
    return tmp_path / 'media'


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user('ada', email='ada@example.org', password='secret')


@pytest.fixture
def claude(monkeypatch):
    '''The backends the runs get, one per attempt; each a scripted Claude unless a test puts in another.'''
    made = []

    def make(script=None):
        backend = ScriptedBackend(script or fakes.claude())
        made.append(backend)
        return backend
    queue = []
    monkeypatch.setattr(jobs, 'make_backend', lambda config: queue.pop(0)() if queue else make())
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    return SimpleNamespace(made=made, next=queue.append, make=make)


def failing_at(number):
    '''A scripted Claude that loses the connection at request *number*.'''
    script = fakes.claude()

    def answer(request, count):
        if count == number:
            raise BackendError('the connection broke off')
        return script(request, count)
    return answer


def start(user, **kwargs):
    run = jobs.start(1, 'Logistic growth', user, PDF, fakes.CATALOG, publication=fakes.PUBLICATION, **kwargs)
    run.reload()
    return run


def queued(user, project=1, title='Logistic growth'):
    return runs.create(project, title, user.pk, PDF, fakes.CATALOG, 'claude-opus-5-5', 'high', 'en',
                       publication=fakes.PUBLICATION)


def test_a_run_ends_with_its_result_and_an_email(user, claude):
    run = start(user)
    assert run.status == runs.DONE
    assert run.result()['document'] == fakes.document()
    assert not run.exists('recording.json') and not run.exists('paper.pdf')
    assert run.state['summary']['items'] == 7 and run.state['attempts'] == 1
    assert run.kept_until - timezone.now() > timedelta(days=6)
    assert len(claude.made[0].requests) == REQUESTS
    [email] = mail.outbox
    assert email.to == ['ada@example.org']
    assert email.subject == 'Your paper for "Logistic growth" is imported'
    assert f'https://example.com/mardmo-llm/projects/1/runs/{run.id}/' in email.body
    assert 'It documents 7 items.' in email.body


def test_the_email_is_in_the_language_the_run_was_started_in(user, claude):
    start(user, language='de')
    [email] = mail.outbox
    assert email.subject == 'Ihr Paper für „Logistic growth“ ist importiert'
    assert 'Es dokumentiert 7 Einträge.' in email.body


def test_the_worked_example_is_the_builtin_one(user, claude):
    start(user)
    system = claude.made[0].requests[1]['system']
    assert any('A worked example' in block['text'] for block in system)


def test_a_user_has_one_run_at_a_time(user, claude):
    queued(user)
    with pytest.raises(jobs.StartError):
        start(user)


def test_a_model_the_site_does_not_allow_does_not_start(user, claude):
    with pytest.raises(ValueError):
        start(user, model='gpt-4')
    assert runs.every() == []


def test_a_failed_run_is_continued_without_sending_again_what_was_answered(user, claude):
    claude.next(lambda: claude.make(failing_at(4)))
    run = start(user)
    assert run.status == runs.FAILED
    assert run.state['error'] == 'BackendError: the connection broke off'
    assert len(run.load()) == 3 and run.exists('paper.pdf')
    assert mail.outbox[0].subject == 'Your paper for "Logistic growth" could not be imported'
    assert 'continue the import' in mail.outbox[0].body

    jobs.continue_run(run)
    run.reload()
    assert run.status == runs.DONE and run.state['attempts'] == 2 and run.state['replayed'] == 3
    assert len(claude.made[1].requests) == REQUESTS - 3
    assert run.result()['usage']['total']['requests'] == REQUESTS
    assert not run.exists('recording.json')


def test_an_interrupted_run_continues_when_it_is_handed_out_again(user, claude):
    claude.next(lambda: claude.make(failing_at(5)))
    run = start(user)
    # as if the worker had been killed while running: the state says running, with no sign of life since
    stale = (timezone.now() - runs.STALE - timedelta(seconds=1)).isoformat()
    run._write('state.json', json.dumps({**run.state, 'status': runs.RUNNING, 'updated': stale}).encode())
    run.reload()
    assert run.status == runs.INTERRUPTED and not run.active

    assert jobs.execute(run.project_id, run.id) == runs.DONE
    assert len(claude.made[1].requests) == REQUESTS - 4


def test_a_missing_key_fails_the_run_with_that_reason(user, monkeypatch, settings):
    settings.MARDMO_LLM = {'api_key_env': 'MARDMO_LLM_TEST_NO_KEY'}
    monkeypatch.delenv('MARDMO_LLM_TEST_NO_KEY', raising=False)
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    run = start(user)
    assert run.status == runs.FAILED
    assert run.state['error'].startswith('BackendError: the environment variable MARDMO_LLM_TEST_NO_KEY')


def test_a_run_handed_out_twice_runs_once(user, claude):
    run = queued(user)
    run.update(status=runs.RUNNING)
    assert jobs.execute(run.project_id, run.id) == runs.RUNNING
    assert claude.made == []
    run.update(status=runs.DONE)
    assert jobs.execute(run.project_id, run.id) == runs.DONE
    assert claude.made == []


def test_a_queued_run_is_cancelled_when_its_turn_comes(user, claude):
    run = queued(user)
    run.update(dispatched=True)                 # handed to django-q: its worker ends it
    assert jobs.cancel(run)
    assert run.status == runs.CANCELLING and not run.active
    assert jobs.execute(run.project_id, run.id) == runs.CANCELLED
    run.reload()
    assert run.status == runs.CANCELLED and not run.exists('paper.pdf')
    assert claude.made == [] and mail.outbox == []
    assert not jobs.cancel(run)


def test_a_running_run_stops_at_its_next_request(user, claude):
    script = fakes.claude()

    def answer(request, count):
        if count == 3:
            runs.every()[0].request_cancel()
        return script(request, count)
    claude.next(lambda: claude.make(answer))
    run = start(user)
    assert run.status == runs.CANCELLED
    assert len(claude.made[0].requests) == 3
    assert not run.exists('recording.json') and not run.exists('paper.pdf') and run.result() is None
    assert mail.outbox == []


def test_a_run_waiting_in_the_add_ons_queue_is_cancelled_at_once(user, claude):
    run = queued(user)                          # not handed on: no worker would ever ask it
    assert jobs.cancel(run)
    run.reload()
    assert run.status == runs.CANCELLED and not run.exists('paper.pdf') and claude.made == []


def test_the_queue_position_counts_the_runs_ahead(user, django_user_model, settings):
    others = [django_user_model.objects.create_user(name) for name in ('bob', 'cy', 'dee')]
    running = queued(others[0])
    running.update(status=runs.RUNNING)
    first, second = queued(others[1], project=2), queued(others[2], project=3)
    assert jobs.queue_position(first) == 1 and jobs.queue_position(second) == 2      # one place
    settings.Q_CLUSTER = {**settings.Q_CLUSTER, 'workers': 2}
    assert jobs.queue_position(first) == 1                  # still one place: one worker stays free
    settings.Q_CLUSTER = {**settings.Q_CLUSTER, 'workers': 3}
    assert jobs.queue_position(first) == 0 and jobs.queue_position(second) == 1
    settings.MARDMO_LLM = {'parallel': 3}
    assert jobs.queue_position(second) == 0
    assert jobs.queue_position(running) == 0


def test_only_slots_runs_are_handed_to_django_q_the_oldest_first(user, django_user_model, settings, monkeypatch):
    handed = []
    monkeypatch.setattr(jobs, '_enqueue', lambda run, config: handed.append(run.project_id))
    settings.Q_CLUSTER = {**settings.Q_CLUSTER, 'workers': 3}                  # two places
    others = [django_user_model.objects.create_user(name) for name in ('bob', 'cy', 'dee')]
    for number, person in enumerate([user] + others, start=1):
        queued(person, project=number)
    jobs.dispatch()
    assert handed == [1, 2]                     # the two oldest; the others wait in the add-on's queue
    jobs.dispatch()
    assert handed == [1, 2]                     # handed on once
    first = runs.of_project(1, user.pk)[0]
    first.update(status=runs.DONE)              # a run ends: the next one goes
    jobs.dispatch()
    assert handed == [1, 2, 3]
    assert [jobs.queue_position(run) for run in runs.of_project(4, others[2].pk)] == [1]


def test_the_resuming_backend_drops_the_recording_where_the_requests_differ():
    class Store:
        def __init__(self, entries):
            self.entries, self.saved = entries, None

        def load(self):
            return self.entries

        def save(self, entries):
            self.saved = list(entries)

        def cancelled(self):
            return False

    from mardmo_llm.backends import digest
    a, b, c = {'n': 1}, {'n': 2}, {'n': 3}
    store = Store([{'request': digest(a), 'response': 'A'}, {'request': digest(c), 'response': 'old C'},
                   {'request': digest(c), 'response': 'old C again'}])
    backend = ResumingBackend(ScriptedBackend(lambda request, number: f'live {request["n"]}'), store)
    assert [backend.send(a), backend.send(b), backend.send(c)] == ['A', 'live 2', 'live 3']
    assert backend.replayed == 1 and len(backend.inner.requests) == 2
    assert [entry['response'] for entry in store.saved] == ['A', 'live 2', 'live 3']


def test_the_resuming_backend_stops_a_cancelled_run():
    store = type('Store', (), {'load': lambda self: [], 'save': lambda self, e: None,
                               'cancelled': lambda self: True})()
    with pytest.raises(Cancelled):
        ResumingBackend(ScriptedBackend(lambda request, number: 'x'), store).send({'n': 1})


def test_no_email_without_an_address(django_user_model, claude):
    nobody = django_user_model.objects.create_user('nobody')
    assert start(nobody).status == runs.DONE
    assert mail.outbox == []



def test_without_rdmos_projects_every_project_exists():
    '''The add-on's own tests run without RDMO: no run is taken for one of a deleted project.'''
    assert jobs.existing_projects(['1', 2]) == {1, 2} and jobs.project_exists(3)


def test_the_email_says_what_the_review_did(user, claude, monkeypatch):
    real = jobs.pipeline.run

    def with_review(*args, **kwargs):
        result = real(*args, **kwargs)
        removed = {'id': 'q2', 'question': 'D1', 'into': None, 'quote': '', 'verified': False, 'page': 1, 'reason': ''}
        used = {**removed, 'id': 'f1'}
        suggested = {'key': 'quantity-q1', 'kind': 'quantity', 'id': 'q1', 'verdict': 'wrong meaning', 'page': None,
                     'place': None, 'reason': None, 'current': None, 'proposed': 'biomass', 'missing': [],
                     'change': None}
        return {**result, 'review': {'removed': [used, removed], 'suggestions': [suggested]}}
    monkeypatch.setattr(jobs.pipeline, 'run', with_review)
    run = start(user, language='de')
    # f1 and q2 were named; the quantities only f1 had go with it
    assert run.state['summary']['removed'] == 5 and run.state['summary']['items'] == 2
    [email] = mail.outbox
    assert 'hat 5 Einträge entfernt' in email.body and 'wiederherstellen' in email.body
    assert len(run.result()['document']['items']) == 7
