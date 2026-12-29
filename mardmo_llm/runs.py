'''A run of the import started in RDMO: a folder in Django's default storage.

A run lives at ``mardmo_llm/projects/<project id>/<run id>/``, as RDMO
keeps the file answers of a project, and holds:

``paper.pdf``
    the uploaded paper, until the run is done or cancelled;
``state.json``
    who started it for which project, publication, model and effort, the
    status and the times (written only by the process that runs it, and at the start);
``recording.json``
    every answer so far, to continue an interrupted run without paying
    again; deleted when the run ends (it holds the paper's text);
``result.json``
    the result of :func:`mardmo_llm.pipeline.run` once the run is done;
``cancel``
    an empty file: the web process asks the run to stop.

The web process writes only ``cancel`` (and the folder at the start), the
process that runs it everything else, so the two never write the same file.
There are no tables: the add-on finds runs by listing the folders.
'''
import json
import secrets
import threading
from datetime import datetime, timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

ROOT = 'mardmo_llm/projects'
KEEP = timedelta(days=7)
'''How long a result is kept (until imported or discarded).'''
HEARTBEAT = 60
'''Seconds between two signs of life of a running run.'''
STALE = timedelta(minutes=5)
'''A running run without a sign of life for this long was interrupted (a restart, a killed worker).'''

QUEUED, RUNNING, DONE, FAILED, CANCELLED = 'queued', 'running', 'done', 'failed', 'cancelled'
INTERRUPTED, CANCELLING = 'interrupted', 'cancelling'
'''Statuses that are not written but follow from the state: a running run that went silent, a run asked to stop.'''
ENDED = (DONE, FAILED, CANCELLED)


def _now():
    return timezone.now().isoformat()


def _time(value):
    return datetime.fromisoformat(value) if value else None


class Run:
    '''A run in the storage; :func:`create` makes one, :func:`get` finds one.'''

    def __init__(self, project_id, run_id, storage=None):
        self.project_id = int(project_id)
        self.id = run_id
        self.storage = storage or default_storage
        self.folder = f'{ROOT}/{self.project_id}/{run_id}'
        self._lock = threading.Lock()
        self._state = None

    def __repr__(self):
        return f'<Run {self.project_id}/{self.id} {self.state.get("status")}>'

    def path(self, name):
        return f'{self.folder}/{name}'

    # files

    def _read(self, name):
        with self.storage.open(self.path(name), 'rb') as file:
            return file.read()

    def _write(self, name, data):
        path = self.path(name)
        if self.storage.exists(path):
            self.storage.delete(path)
        self.storage.save(path, ContentFile(data))

    def exists(self, name):
        return self.storage.exists(self.path(name))

    def delete(self, name):
        if self.exists(name):
            self.storage.delete(self.path(name))

    # state

    @property
    def state(self):
        '''The state as written last (read once; :meth:`reload` reads it again).'''
        if self._state is None:
            self.reload()
        return self._state

    def reload(self):
        for attempt in range(3):            # a reader may meet the file while it is written
            try:
                self._state = json.loads(self._read('state.json'))
                return self._state
            except (json.JSONDecodeError, FileNotFoundError):
                if attempt == 2:
                    raise
                threading.Event().wait(0.2)

    def update(self, **changes):
        '''Write *changes* into the state (and the time of this sign of life).'''
        with self._lock:
            state = {**self.state, **changes, 'updated': _now()}
            self._write('state.json', json.dumps(state, indent=1, ensure_ascii=False).encode())
            self._state = state

    @property
    def user_id(self):
        return self.state['user']

    @property
    def stale(self):
        updated = _time(self.state.get('updated'))
        return updated is None or timezone.now() - updated > STALE

    @property
    def status(self):
        '''The status as the user sees it: also ``interrupted`` and ``cancelling``.'''
        status = self.state['status']
        if status in (QUEUED, RUNNING) and self.cancel_requested():
            return CANCELLING
        if status == RUNNING and self.stale:
            return INTERRUPTED
        return status

    @property
    def active(self):
        '''Queued or running (not interrupted, not asked to stop): the user's one run at a time.'''
        return self.status in (QUEUED, RUNNING)

    @property
    def finished(self):
        return _time(self.state.get('finished'))

    @property
    def kept_until(self):
        '''When the result of a done run is deleted (by :func:`mardmo_llm.jobs.clean_up`).'''
        return self.finished + KEEP if self.finished and self.state['status'] == DONE else None

    # cancel

    def request_cancel(self):
        self._write('cancel', b'')

    def cancel_requested(self):
        return self.exists('cancel')

    # recording (the store of ResumingBackend)

    def load(self):
        return json.loads(self._read('recording.json')) if self.exists('recording.json') else []

    def save(self, entries):
        self._write('recording.json', json.dumps(entries, ensure_ascii=False).encode())
        self.update()

    def cancelled(self):
        return self.cancel_requested()

    # result

    def result(self):
        return json.loads(self._read('result.json')) if self.exists('result.json') else None

    def write_result(self, result):
        self._write('result.json', json.dumps(result, indent=1, ensure_ascii=False).encode())

    def remove(self):
        '''Delete the whole folder.'''
        __, files = self.storage.listdir(self.folder)
        for name in files:
            self.storage.delete(self.path(name))


def create(project_id, project_title, user_id, pdf, catalog, model, effort, language, file_name=None,
           publication=None, storage=None):
    '''A new queued run of the paper *pdf* (bytes or a file) for the project; it does not start it.

    *publication* is the paper as the user named it (:func:`mardmo_llm.paper.look_up`).
    '''
    run = Run(project_id, secrets.token_hex(16), storage)
    data = pdf if isinstance(pdf, bytes) else pdf.read()
    run._write('paper.pdf', data)
    run._state = {
        'project': run.project_id, 'project_title': project_title, 'user': user_id, 'catalog': catalog,
        'file_name': file_name or 'paper.pdf', 'publication': publication,
        'model': model, 'effort': effort, 'language': language, 'status': QUEUED, 'created': _now(),
        'started': None, 'finished': None, 'attempts': 0, 'error': None, 'replayed': 0, 'summary': None,
    }
    run.update()
    return run


def get(project_id, run_id, storage=None):
    '''The run, or ``None`` if there is none (also for an ID that is no run ID).'''
    if not (isinstance(run_id, str) and len(run_id) == 32 and all(c in '0123456789abcdef' for c in run_id)):
        return None
    run = Run(project_id, run_id, storage)
    return run if run.exists('state.json') else None


def every(storage=None):
    '''All runs of all projects (by listing the storage).'''
    storage = storage or default_storage
    if not storage.exists(ROOT):
        return []
    found = []
    projects, __ = storage.listdir(ROOT)
    for project in projects:
        if not project.isdigit():
            continue
        folders, __ = storage.listdir(f'{ROOT}/{project}')
        found += [run for run in (get(project, folder, storage) for folder in folders) if run is not None]
    return found


def of_project(project_id, user_id, storage=None):
    '''The user's runs for the project, the newest first.'''
    storage = storage or default_storage
    folder = f'{ROOT}/{int(project_id)}'
    if not storage.exists(folder):
        return []
    folders, __ = storage.listdir(folder)
    found = [run for run in (get(project_id, name, storage) for name in folders) if run is not None]
    return sorted((run for run in found if run.user_id == user_id), key=lambda run: run.state['created'],
                  reverse=True)


def active_run(user_id, storage=None):
    '''The user's queued or running run, if any.'''
    return next((run for run in every(storage) if run.user_id == user_id and run.active), None)


def queue_position(run, workers, storage=None):
    '''Where *run* waits: 0 if a worker takes it at once, else its number in the queue.

    The runs ahead are the running ones and the queued ones started
    earlier; *workers* run at the same time.
    '''
    if run.status != QUEUED:
        return 0
    created = run.state['created']
    ahead = sum(1 for other in every(storage) if other.id != run.id and (
        other.status == RUNNING or (other.status == QUEUED and other.state['created'] < created)))
    return max(0, ahead + 1 - workers)
