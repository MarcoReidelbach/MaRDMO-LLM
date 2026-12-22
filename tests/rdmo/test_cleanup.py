'''Runs of deleted projects and the clean-up schedule, with RDMO's projects.

A project may be deleted on another site of a multisite instance, where the
add-on does not run: the tests delete it behind the add-on's back.
'''
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from django_q.models import Schedule

from mardmo_llm import jobs, runs
from mardmo_llm.apps import _schedule_clean_up
from mardmo_llm.backends import ScriptedBackend

from .. import fakes
from .test_front_end import PDF, page, started

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    from MaRDMO.exchange import preview
    monkeypatch.setattr(jobs, 'make_backend', lambda config: ScriptedBackend(fakes.claude()))
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    monkeypatch.setattr(preview, 'labels', lambda identifiers: {})


def queued(user, project):
    return runs.create(project.id, project.title, user.pk, PDF, fakes.CATALOG, 'claude-opus-5-5', 'high', 'en',
                       'logistic.pdf')


def done(client, user, project):
    client.force_login(user)
    started(client, project)
    [run] = runs.every()
    assert run.status == runs.DONE
    mail.outbox.clear()
    return run


def test_a_running_run_stops_before_its_next_request_when_its_project_is_deleted(client, ada, make_project,
                                                                                monkeypatch):
    project = make_project(ada)
    script = fakes.claude()

    def deleting(request, number):
        if number == 3:
            project.delete()
        return script(request, number)

    backend = ScriptedBackend(deleting)
    monkeypatch.setattr(jobs, 'make_backend', lambda config: backend)
    client.force_login(ada)
    started(client, project)
    assert len(backend.requests) == 3               # the fourth request is not sent
    assert runs.every() == []                       # the paper and the recording are gone
    [message] = mail.outbox
    assert message.subject == 'Your paper for "Logistic growth" was not imported'
    assert 'The import of your paper "logistic.pdf" was stopped because its project "Logistic growth" was ' \
           'deleted.' in message.body
    assert 'http' not in message.body               # no link: the run is gone


def test_a_queued_run_of_a_deleted_project_does_not_start(ada, make_project):
    project = make_project(ada)
    run = queued(ada, project)
    project.delete()
    assert jobs.execute(run.project_id, run.id) == jobs.DELETED
    assert runs.every() == [] and len(mail.outbox) == 1


def test_the_clean_up_deletes_a_done_run_of_a_deleted_project_with_a_short_email(client, ada, make_project):
    project = make_project(ada)
    run = done(client, ada, project)
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}         # its project is still there
    project.delete()
    assert jobs.clean_up() == {'deleted': 1, 'expired': 0}
    assert runs.get(run.project_id, run.id) is None
    [message] = mail.outbox
    assert 'The result of your paper "logistic.pdf" was deleted because its project "Logistic growth" was ' \
           'deleted.' in message.body


@pytest.mark.parametrize('case', ['imported elsewhere', 'cancelled'])
def test_no_email_where_nothing_is_lost(client, ada, make_project, case):
    project, other = make_project(ada), make_project(ada, title='Second try')
    run = done(client, ada, project)
    if case == 'imported elsewhere':
        run.update(handed_over=other.id)
    else:
        run.update(status=runs.CANCELLED)
    project.delete()
    assert jobs.clean_up() == {'deleted': 1, 'expired': 0}
    assert runs.every() == [] and mail.outbox == []


def test_the_clean_up_leaves_a_running_run_to_its_worker(ada, make_project):
    project = make_project(ada)
    run = queued(ada, project)
    run.update(status=runs.RUNNING)                 # alive: its worker stops it before its next request
    project.delete()
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}
    assert runs.get(run.project_id, run.id) is not None and mail.outbox == []


def test_the_clean_up_deletes_results_after_their_seven_days(client, ada, make_project):
    project = make_project(ada)
    run = done(client, ada, project)
    assert run.kept_until - run.finished == timedelta(days=7)
    run.update(finished=(timezone.now() - timedelta(days=6)).isoformat())
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}
    run.update(finished=(timezone.now() - timedelta(days=8)).isoformat())
    assert jobs.clean_up() == {'deleted': 0, 'expired': 1}
    assert runs.every() == [] and mail.outbox == []                 # the date was on the page and in the email


def test_the_page_of_a_run_of_a_deleted_project_says_so(client, ada, make_project, django_user_model):
    project = make_project(ada)
    run = done(client, ada, project)
    address = page(run)
    project.delete()
    response = client.get(address)                  # before the clean-up: the run is still there
    assert response.status_code == 410
    text = response.content.decode()
    assert 'This import was stopped because its project was deleted.' in text and 'Show summary' not in text
    jobs.clean_up()
    assert client.get(address).status_code == 410   # after it: the same
    run = done(client, ada, make_project(ada))      # someone else's run of an existing project stays hidden
    client.force_login(django_user_model.objects.create_user('bob', password='secret'))
    assert client.get(page(run)).status_code == 404


def test_migrate_schedules_the_clean_up_for_this_sites_cluster_only(settings):
    Schedule.objects.filter(name=jobs.SCHEDULE).delete()
    _schedule_clean_up()
    _schedule_clean_up()                            # every migrate: still one schedule
    [schedule] = Schedule.objects.filter(name=jobs.SCHEDULE)
    assert schedule.func == 'mardmo_llm.jobs.clean_up'
    assert (schedule.schedule_type, schedule.minutes, schedule.repeats) == (Schedule.MINUTES, 5, -1)
    assert schedule.cluster == settings.Q_CLUSTER['name']
