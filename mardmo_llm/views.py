'''The run's page.  For now its state as JSON; RDMO's page with the result and the handoff follows.

A run belongs to the user who started it: nobody else sees it (a site
manager neither, since the paper may not be theirs to read).
'''
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse

from . import jobs, runs


def public_state(run):
    '''What the page shows of *run*.'''
    state = run.state
    kept = run.kept_until
    return {
        'status': run.status, 'position': jobs.queue_position(run) if run.status == runs.QUEUED else None,
        'model': state['model'], 'effort': state['effort'], 'created': state['created'],
        'finished': state['finished'], 'error': state['error'], 'summary': state['summary'],
        'kept_until': kept.isoformat() if kept else None,
    }


@login_required
def run(request, project_id, run_id):
    found = runs.get(project_id, run_id)
    if found is None or found.user_id != request.user.pk:
        raise Http404
    return JsonResponse(public_state(found))
