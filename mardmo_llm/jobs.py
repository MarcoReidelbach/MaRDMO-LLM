'''Runs of the import started in RDMO: queued, run, continued, cancelled; an email at the end.

:func:`start` puts a run (:mod:`mardmo_llm.runs`) into django-q's queue
(``runner: 'django-q'``, as rdmo-plugins-llm-views runs its calls) or into
a thread of the web process (``runner: 'thread'``).  :func:`execute` is the
task: it runs the pipeline with a :class:`~mardmo_llm.backends.ResumingBackend`,
so a run that was interrupted (a restart, a failed attempt) continues
from its recording and only sends what is still missing.

django-q hands a task out again when it was not finished within
``Q_CLUSTER['retry']`` seconds.  :func:`execute` therefore does nothing for
a run that is running elsewhere (a sign of life within
:data:`~mardmo_llm.runs.STALE`) or has ended, and continues a run whose
worker went silent.
'''
import json
import logging
import os
import tempfile
import threading
from importlib import resources
from pathlib import Path

from django.utils import timezone, translation
from django.utils.translation import gettext as _

from . import notify, pipeline, runs
from .backends import AnthropicBackend, Cancelled, ReplayBackend, ResumingBackend
from .benchmark import as_example
from .config import settings as load_settings

logger = logging.getLogger(__name__)


class StartError(ValueError):
    '''A run that may not start (the user has one already); the message is for the user.'''


def services():
    '''MaRDMO's services (the pipeline's search, item, check and schema).'''
    from MaRDMO import services as mardmo_services
    return mardmo_services


def make_backend(config):
    '''Where the requests of a run go: the endpoint of the settings, with the key from the environment.'''
    if config.replay:
        return ReplayBackend(config.replay)
    return AnthropicBackend(base_url=config.base_url, api_key_env=config.api_key_env)


def example(config):
    '''The worked example of the settings, as the model sees it (or ``None``).'''
    if config.example is None:
        return None
    if config.example == 'builtin':
        text = resources.files('mardmo_llm').joinpath('examples/white_2006.json').read_text(encoding='utf-8')
    else:
        text = Path(config.example).read_text(encoding='utf-8')
    return as_example(json.loads(text))


def workers():
    '''How many runs django-q works on at the same time (its ``Q_CLUSTER['workers']``).'''
    from django.conf import settings
    configured = (getattr(settings, 'Q_CLUSTER', None) or {}).get('workers')
    return int(configured or os.cpu_count() or 1)


def queue_position(run):
    '''0 if *run* is worked on (or a worker is free), else its number in the queue.'''
    if load_settings().runner == 'thread':
        return 0
    return runs.queue_position(run, workers())


# start, continue, cancel (the web process)

def start(project_id, project_title, user, pdf, catalog, model=None, effort=None, language='en', file_name=None):
    '''Create a run of the paper *pdf* for the project and queue it; returns the run.

    A user has one run at a time (queued or running): another start is a
    :class:`StartError`.  *model* and *effort* must be allowed by the
    settings (a ValueError otherwise).
    '''
    config = load_settings()
    model, effort = config.model(model), config.effort_level(effort)
    if runs.active_run(user.pk) is not None:
        raise StartError(_('You have a paper in progress already. Start the next one when it is done.'))
    run = runs.create(project_id, project_title, user.pk, pdf, catalog, model, effort, language, file_name)
    _enqueue(run, config)
    return run


def continue_run(run):
    '''Queue an interrupted or failed run again: it goes on from its recording.'''
    if run.status not in (runs.INTERRUPTED, runs.FAILED):
        raise StartError(_('Only an interrupted or failed run can be continued.'))
    other = runs.active_run(run.user_id)
    if other is not None and other.id != run.id:
        raise StartError(_('You have a paper in progress already. Continue this one when it is done.'))
    run.update(status=runs.QUEUED, error=None)
    _enqueue(run, load_settings())
    return run


def discard(run):
    '''Delete a run that is not queued or running (its result, recording and paper).'''
    if run.active or run.status == runs.CANCELLING:
        raise StartError(_('A paper in progress cannot be discarded: cancel it first.'))
    run.remove()


def cancel(run):
    '''Ask a queued or running run to stop; it ends as cancelled with its next request (or when it starts).'''
    if run.state['status'] in runs.ENDED:
        return False
    run.request_cancel()
    return True


def _enqueue(run, config):
    if config.runner == 'thread':
        thread = threading.Thread(target=_in_thread, args=(run.project_id, run.id), daemon=True,
                                  name=f'mardmo_llm {run.id}')
        thread.start()
        return thread
    from django_q.tasks import async_task
    return async_task('mardmo_llm.jobs.execute', run.project_id, run.id, task_name=f'mardmo_llm {run.id}',
                      group='mardmo_llm', timeout=config.timeout)


def _in_thread(project_id, run_id):
    from django.db import connection
    try:
        execute(project_id, run_id)
    finally:
        connection.close()


# the run (the worker)

class _Heartbeat:
    '''Writes a sign of life into the run's state while a long request is out.'''

    def __init__(self, run):
        self.run, self.stop = run, threading.Event()
        self.thread = threading.Thread(target=self._beat, daemon=True)

    def _beat(self):
        while not self.stop.wait(runs.HEARTBEAT):
            try:
                self.run.update()
            except Exception:                   # noqa: BLE001 (a missed beat is no reason to stop the run)
                logger.exception('mardmo_llm: no sign of life written for %r', self.run)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()


def execute(project_id, run_id):
    '''Run (or continue) the run; the task of django-q. Returns the status it ends with.'''
    run = runs.get(project_id, run_id)
    if run is None:
        return None
    if run.state['status'] in runs.ENDED and run.state['status'] != runs.FAILED:
        return run.state['status']
    if run.state['status'] == runs.RUNNING and not run.stale:
        return runs.RUNNING                     # handed out again while it runs elsewhere
    if run.cancel_requested():
        return _cancelled(run)
    if run.state['status'] == runs.FAILED:
        return runs.FAILED                      # continued only by continue_run
    config = load_settings()
    run.update(status=runs.RUNNING, started=run.state['started'] or timezone.now().isoformat(),
               attempts=run.state['attempts'] + 1, error=None)
    backend = None
    try:
        backend = ResumingBackend(make_backend(config), run)       # no key: the run fails with that reason
        # The language model is talked to in English, as the documentation is written in English,
        # whatever the language of the page the run was started on (that one is for its email)
        with _Heartbeat(run), _local_copy(run) as pdf, translation.override('en'):
            result = pipeline.run(pdf, run.state['catalog'], services(), backend, model=run.state['model'],
                                  effort=run.state['effort'], example=example(config),
                                  log=lambda text: logger.info('mardmo_llm %s: %s', run.id, text))
    except Cancelled:
        return _cancelled(run)
    except Exception as error:                  # noqa: BLE001 (every failure ends the run as failed)
        logger.exception('mardmo_llm: run %r failed', run)
        run.update(status=runs.FAILED, error=_reason(error), replayed=backend.replayed if backend else 0,
                   finished=timezone.now().isoformat())
        notify.run_ended(run)
        return runs.FAILED
    run.write_result(result)
    run.delete('recording.json')
    run.delete('paper.pdf')
    usage = result['usage']['total']
    run.update(status=runs.DONE, finished=timezone.now().isoformat(), replayed=backend.replayed, summary={
        'items': len(result['document'].get('items', [])), 'claims': len(result['claims']),
        'unresolved': len(result['unresolved']), 'cost': usage['cost'], 'seconds': result['seconds']})
    notify.run_ended(run)
    return runs.DONE


def _cancelled(run):
    run.delete('recording.json')
    run.delete('paper.pdf')
    run.update(status=runs.CANCELLED, finished=timezone.now().isoformat())
    return runs.CANCELLED


def _reason(error):
    '''What the user may read of *error*: its kind and its first line, short (never the paper's text).'''
    text = str(error).strip().splitlines()[0] if str(error).strip() else ''
    return f'{type(error).__name__}: {text}'[:300]


class _local_copy:
    '''The paper as a local file for the pipeline (the storage may be remote), removed afterwards.'''

    def __init__(self, run):
        self.run = run
        self.path = None

    def __enter__(self):
        handle, name = tempfile.mkstemp(suffix='.pdf', prefix='mardmo_llm_')
        with os.fdopen(handle, 'wb') as file:
            file.write(self.run._read('paper.pdf'))
        self.path = Path(name)
        return self.path

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
