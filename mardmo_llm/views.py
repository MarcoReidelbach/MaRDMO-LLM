'''The run's page: its state, cancel, continue, discard, and "Show summary" (MaRDMO's import).

A run belongs to the user who started it: nobody else sees it (a site
manager neither, since the paper may not be theirs to read).  The page is
reached from the email and from "Import values" → "Paper (PDF)" of the
project.  "Show summary" hands the result to MaRDMO's import summary
(``MaRDMO.documents.offer``) with the claims of the result as notes at their
items, into the run's project or, if that one got answers in the meantime,
into another empty project of the same catalog.

RDMO and MaRDMO are imported where they are used, so that the add-on's
URLs load without them (its tests of the runs).
'''
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from . import jobs, runs
from .config import settings as load_settings


def _projects(user):
    '''The projects of the model catalog *user* may import into whose interview is still empty.'''
    from rdmo.projects.models import Project

    from .imports import is_empty, is_model_project
    candidates = Project.objects.filter(memberships__user=user, memberships__role__in=('owner', 'manager'))
    return [project for project in candidates.distinct().order_by('title')
            if is_model_project(project) and user.has_perm('projects.import_project_object', project)
            and is_empty(project)]


def _project(run):
    from rdmo.projects.models import Project
    return Project.objects.filter(pk=run.project_id).first()


def notes(claims):
    '''The result's *claims* as MaRDMO's import summary shows them at their items (``documents.offer``).

    Claims of what the portal or Wikidata say (basis ``external``) are no
    statements of the paper and are left out.
    '''
    found = []
    for claim in claims or ():
        if claim.get('basis') not in ('stated', 'inferred'):
            continue
        evidence = claim.get('evidence') or {}
        found.append({'item': claim.get('item'), 'field': claim.get('key'), 'basis': claim['basis'],
                      'page': evidence.get('page'), 'locator': evidence.get('locator') or '',
                      'quote': evidence.get('quote') or '', 'reason': claim.get('reason') or '',
                      'verified': claim.get('verified')})
    return found


def _context(request, run, message=None):
    result, targets = None, []
    if run.status == runs.DONE:
        result = run.result()
        targets = _projects(request.user)
    claims = result['claims'] if result else []
    items = result['document'].get('items', []) if result else []
    portal = sum(1 for item in items if item['id'].startswith('mardi:'))
    wikidata = sum(1 for item in items if item['id'].startswith('wikidata:'))
    return {
        'run': run, 'state': run.state, 'status': run.status, 'project': _project(run),
        'position': jobs.queue_position(run) if run.status == runs.QUEUED else None,
        'kept_until': run.kept_until,
        'total': len(items), 'new': len(items) - portal - wikidata, 'from_portal': portal, 'from_wikidata': wikidata,
        'claims': len(claims), 'verified': sum(1 for claim in claims if claim.get('verified')),
        'not_found': sum(1 for claim in claims if claim.get('basis') == 'stated' and not claim.get('verified')),
        'inferred': sum(1 for claim in claims if claim.get('basis') == 'inferred'),
        'external': sum(1 for claim in claims if claim.get('basis') == 'external'),
        'unresolved': result['unresolved'] if result else [],
        'targets': targets, 'own_target': any(target.pk == run.project_id for target in targets),
        'charged': load_settings().charged, 'message': message,
    }


def _page(request, run, message=None):
    return render(request, 'mardmo_llm/run.html', _context(request, run, message), status=200)


@login_required
def run(request, project_id, run_id):
    found = runs.get(project_id, run_id)
    if found is not None and found.user_id != request.user.pk:
        raise Http404
    if not jobs.project_exists(project_id):
        # the run is stopped and deleted with its project (by its worker or the clean-up): nothing to do here.
        # An address without the project's ID, so that RDMO's "Back to project" does not lead to it
        return redirect('mardmo_llm:deleted')
    if found is None:
        raise Http404
    if request.method != 'POST':
        return _page(request, found)
    action = request.POST.get('action')
    try:
        if action == 'cancel':
            jobs.cancel(found)
        elif action == 'continue':
            jobs.continue_run(found)
        elif action == 'discard':
            jobs.discard(found)
            return redirect('project', project_id) if _project(found) else redirect('projects')
        elif action == 'import':
            return _hand_over(request, found)
    except jobs.StartError as error:
        found.reload()
        return _page(request, found, str(error))
    return redirect(request.path)


def _hand_over(request, run):
    '''MaRDMO's import summary of the run's result, for the chosen project.'''
    from MaRDMO.documents import offer
    from rdmo.projects.models import Project

    from .imports import is_model_project
    result = run.result() if run.status == runs.DONE else None
    if result is None:
        return _page(request, run, _('This paper has no result to import.'))
    target = Project.objects.filter(pk=request.POST.get('project') or run.project_id).first()
    if target is None or not is_model_project(target):
        return _page(request, run, _('Choose a project of the model catalog to import into.'))
    name = _('%(file)s (read by %(model)s)') % {'file': run.state.get('file_name') or 'paper.pdf',
                                                'model': run.state['model']}
    hints = [_('Left open by the import of the paper: %(problem)s') % {'problem': problem}
             for problem in result['unresolved']]
    run.update(handed_over=target.pk)           # from now on, answers in the project mean: imported
    return offer(request, target, result['document'], name, hints, notes=notes(result['claims']),
                 source=jobs.source(run))


@login_required
def deleted(request):
    '''Where the page of a run of a deleted project leads: the run is gone with its project.'''
    return render(request, 'mardmo_llm/run_deleted.html', status=410)
