'''Runs of deleted projects, of imported results, and the nightly clean-up, with RDMO's projects.

A project may be deleted on another site of a multisite instance, where the
add-on does not run: the tests delete it behind the add-on's back.
'''
from datetime import timedelta
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from django_q.models import Schedule

from mardmo_llm import checks, jobs, paper, runs
from mardmo_llm.backends import ScriptedBackend

from .. import fakes
from .test_front_end import PDF, page, started, with_white

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    from MaRDMO.exchange import preview
    monkeypatch.setattr(jobs, 'make_backend', lambda config: ScriptedBackend(fakes.claude()))
    monkeypatch.setattr(jobs, 'services', lambda: fakes.Services())
    monkeypatch.setattr(paper, 'title_of', lambda scheme, identifier: 'Logistic growth of populations')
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
    assert mail.outbox == []                        # no email: the user deleted the project


def test_a_queued_run_of_a_deleted_project_does_not_start(ada, make_project):
    project = make_project(ada)
    run = queued(ada, project)
    project.delete()
    assert jobs.execute(run.project_id, run.id) == jobs.DELETED
    assert runs.every() == [] and mail.outbox == []


@pytest.mark.parametrize('status', [runs.DONE, runs.CANCELLED, runs.FAILED])
def test_the_clean_up_deletes_an_ended_run_of_a_deleted_project(client, ada, make_project, status):
    project = make_project(ada)
    run = done(client, ada, project)
    run.update(status=status)
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}         # its project is still there
    project.delete()
    assert jobs.clean_up() == {'deleted': 1, 'expired': 0}
    assert runs.get(run.project_id, run.id) is None and mail.outbox == []


def test_the_clean_up_leaves_a_running_run_to_its_worker(ada, make_project):
    project = make_project(ada)
    run = queued(ada, project)
    run.update(status=runs.RUNNING)                 # alive: its worker stops it before its next request
    project.delete()
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}
    assert runs.get(run.project_id, run.id) is not None


def test_the_clean_up_deletes_results_after_their_seven_days(client, ada, make_project):
    project = make_project(ada)
    run = done(client, ada, project)
    assert run.kept_until - run.finished == timedelta(days=7)
    run.update(finished=(timezone.now() - timedelta(days=6)).isoformat())
    assert jobs.clean_up() == {'deleted': 0, 'expired': 0}
    run.update(finished=(timezone.now() - timedelta(days=8)).isoformat())
    assert jobs.clean_up() == {'deleted': 0, 'expired': 1}
    assert runs.every() == [] and mail.outbox == []                 # the date was on the page and in the email


def test_an_imported_result_is_deleted_at_once(client, ada, make_project, monkeypatch):
    from MaRDMO import documents
    monkeypatch.setattr(documents, 'start', lambda function, *args: function(*args))   # MaRDMO's job at once
    project = make_project(ada)
    run = done(client, ada, project)
    with_white(run)
    client.post(page(run), {'action': 'import', 'project': project.id})
    assert runs.get(run.project_id, run.id) is not None             # the summary: not imported yet
    summary = f'/api/v1/projects/projects/{project.id}/imports/mardmo-document/'           # MaRDMO's step
    client.post(summary, {'step': 'import'})
    assert project.values.exists()                                  # MaRDMO wrote the result into the project
    assert runs.get(run.project_id, run.id) is None                 # and the add-on deleted its run


def test_another_tools_import_leaves_the_runs_alone(client, ada, make_project):
    from MaRDMO.signals import document_imported
    project = make_project(ada)
    run = done(client, ada, project)
    document_imported.send(sender=None, project=project, source=None)                   # an upload
    document_imported.send(sender=None, project=project, source='another tool: 7')
    document_imported.send(sender=None, project=project, source=f'mardmo_llm:{project.id}/{"0" * 32}')
    assert runs.get(run.project_id, run.id) is not None


def test_the_page_of_a_run_of_a_deleted_project_says_so(client, ada, make_project, django_user_model):
    project = make_project(ada)
    run = done(client, ada, project)
    address = page(run)
    project.delete()
    deleted = reverse('mardmo_llm:deleted')
    response = client.get(address)                  # before the clean-up: the run is still there
    assert response.status_code == 302 and response.url == deleted
    response = client.get(deleted)
    text = response.content.decode()
    assert response.status_code == 410
    assert 'This import was stopped because its project was deleted.' in text and 'Show summary' not in text
    assert 'Back to project' not in text            # RDMO's link would lead to the deleted project
    jobs.clean_up()
    assert client.get(address).url == deleted       # after it: the same
    run = done(client, ada, make_project(ada))      # someone else's run of an existing project stays hidden
    client.force_login(django_user_model.objects.create_user('bob', password='secret'))
    assert client.get(page(run)).status_code == 404


def test_the_admin_schedules_the_nightly_clean_up_for_this_sites_cluster_only(settings):
    assert [found.id for found in checks.check_schedule(None, databases=['default'])] == ['mardmo_llm.W009']
    out = StringIO()
    call_command('mardmo_llm_schedule', stdout=out)
    assert out.getvalue().startswith("Created the schedule 'mardmo_llm clean up'")
    [schedule] = Schedule.objects.filter(name=jobs.SCHEDULE)
    assert schedule.func == 'mardmo_llm.jobs.clean_up' and schedule.cluster == settings.Q_CLUSTER['name']
    assert (schedule.schedule_type, schedule.repeats) == (Schedule.DAILY, -1)
    tonight = timezone.localtime(schedule.next_run)
    assert (tonight.hour, tonight.minute) == (jobs.AT, 0) and tonight > timezone.now()
    assert tonight - timezone.now() <= timedelta(days=1)
    # run again: updated, still one, an admin's time kept
    schedule.next_run = tonight + timedelta(hours=1)
    schedule.save()
    call_command('mardmo_llm_schedule', stdout=out)
    [again] = Schedule.objects.filter(name=jobs.SCHEDULE)
    assert again.next_run == schedule.next_run and 'Updated the schedule' in out.getvalue()
    assert checks.check_schedule(None, databases=['default']) == []
    assert checks.check_schedule(None) == []        # without --database: no look into the tables


def test_nothing_creates_the_schedule_by_itself():
    assert not Schedule.objects.filter(name=jobs.SCHEDULE).exists()     # the test database went through migrate


def test_a_new_site_without_tables_can_be_migrated(monkeypatch):
    '''manage.py migrate runs the checks of the database before it makes the tables.'''
    from django.db import OperationalError
    from django_q.models import Schedule

    from mardmo_llm import checks

    def missing(*args, **kwargs):
        raise OperationalError('no such table: django_q_schedule')
    assert [found.id for found in checks.check_schedule(None, databases=['default'])] == ['mardmo_llm.W009']
    monkeypatch.setattr(Schedule.objects, 'filter', missing)
    assert checks.check_schedule(None, databases=['default']) == []
