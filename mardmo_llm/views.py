'''The run's page: its state, cancel, continue, discard, and "Show summary" (MaRDMO's import).

A run belongs to the user who started it: nobody else sees it (a site
manager neither, since the paper may not be theirs to read).  The page is
reached from the email and from "Paper (PDF)" under "Export / Import" of
the project.  "Show summary" hands the result to MaRDMO's import summary
(``MaRDMO.documents.offer``) with the claims of the result as the provenance
of the document (MaRDMO#359, :func:`provenance`), into the run's project or,
if that one got answers in the meantime, into another empty project of the
same catalog.

If the model reviewed its documentation (:mod:`mardmo_llm.review`), the page
also lists what the review took out, to restore, and what it suggests, to
accept or reject.  The decisions are kept in the run's state; the result
itself stays as it was made.

RDMO and MaRDMO are imported where they are used, so that the add-on's
URLs load without them (its tests of the runs).
'''
import re

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from . import jobs, runs
from . import review as reviews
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


# A claim on a row of a block, as the passes name it ("element #3")
_ROW = re.compile(r'(.+) #(\d+)')


def provenance(result, state):
    '''The provenance block of the result's document (MaRDMO's exchange format, #359): who made it, and its claims.

    The producer is the add-on with the language model and the guide; the
    date is when the run finished.  A claim on a row ("element #3") becomes
    ``key`` and ``row``; claims whose form MaRDMO would refuse (a stated
    claim without evidence, a quote too long) are left out, so that the
    document is not refused for them.
    '''
    from MaRDMO.exchange.provenance import check_provenance

    from . import __version__
    producer = {'name': 'mardmo-llm', 'version': __version__}
    producer.update({key: str(value) for key, value in (('model', state.get('model') or result.get('model')),
                                                         ('guide', result.get('guide'))) if value})
    block = {'producer': producer}
    if state.get('finished'):
        block['date'] = state['finished']
    claims = []
    for claim in result.get('claims') or ():
        converted = _claim(claim)
        if converted and not check_provenance({'provenance': {**block, 'claims': [converted]}}):
            claims.append(converted)
    block['claims'] = claims
    return block


def _claim(claim):
    '''A claim of the result in the form of the exchange format, or ``None``.'''
    if not isinstance(claim, dict) or not claim.get('item') or not claim.get('key'):
        return None
    converted = {'item': claim['item'], 'key': claim['key'], 'basis': claim.get('basis')}
    match = _ROW.fullmatch(claim['key'])
    if match:
        converted.update(key=match.group(1), row=int(match.group(2)))
    evidence = {key: value for key, value in (claim.get('evidence') or {}).items() if value not in (None, '')}
    if evidence:
        converted['evidence'] = evidence
    if claim.get('reason'):
        converted['reason'] = claim['reason']
    if isinstance(claim.get('verified'), bool):
        converted['verified'] = claim['verified']
    return converted


LABELS = {
    'D1': gettext_lazy("Part of the paper's analysis, not of a model"),
    'D2': gettext_lazy('Only cited or listed in the paper'),
    'D3': gettext_lazy('Not computed in the paper'),
    'D4': gettext_lazy('Another form of a model that is documented already'),
    'copied wrongly': gettext_lazy('the formula differs from the paper'),
    'wrong correction': gettext_lazy('the formula was corrected although the paper is right'),
    'misprint': gettext_lazy('the paper seems to have a misprint in this formula'),
    'wrong meaning': gettext_lazy('the quantity has another meaning in the paper'),
    'too general': gettext_lazy('the item is too general for this quantity'),
    'wrong item': gettext_lazy('the item is not this quantity'),
    'wrong definition': gettext_lazy('the defining formula is not the definition'),
    'missing definition': gettext_lazy('the paper defines this quantity by a formula'),
    'wrong property': gettext_lazy('a property is wrong'),
    'property': gettext_lazy('the formula is marked dimensional, but all its quantities are dimensionless'),
}
SECTIONS = {
    'Mathematical Model': gettext_lazy('mathematical model'),
    'Mathematical Formulation': gettext_lazy('formula'),
    'Quantity': gettext_lazy('quantity'),
    'Task': gettext_lazy('task'),
}


def _math(text):
    '''*text* of the model with its formulas in the delimiters the page typesets (``$x$`` is not one).'''
    return re.sub(r'\$\$?([^$]+)\$\$?', r'\\(\1\\)', str(text or ''))


def _review(result):
    '''What the page shows of the review of an applied *result* (``None``: there is nothing to show).'''
    found = result.get('reviewed')
    if not found or not (found['groups'] or found['suggestions'] or found['no_model']):
        return None
    groups = [{**group, 'label': LABELS[group['question']],
               'entries': [{**entry, 'reason': _math(entry['reason']), 'quote': _math(entry['quote']),
                            'section_label': SECTIONS.get(entry['section'], entry['section'])}
                           for entry in group['entries']]} for group in found['groups']]
    suggestions = [{**suggestion, 'reason': _math(suggestion['reason']),
                    'text': _math(suggestion['proposed']),
                    'label': LABELS.get('property' if suggestion['kind'] == 'property' else suggestion['verdict'],
                                        suggestion['verdict'])}
                   for suggestion in found['suggestions']]
    return {'groups': groups, 'suggestions': suggestions, 'no_model': found['no_model'],
            'formulas': any(suggestion['kind'] == 'formula' for suggestion in suggestions)
            or any(r'\(' in text for group in groups for entry in group['entries']
                   for text in (entry['reason'], entry['quote']))
            or any(r'\(' in text for suggestion in suggestions for text in (suggestion['reason'], suggestion['text']))}


def _decide(run, action, key):
    '''Keep the user's decision on the group or suggestion *key* of the review in the run's state.'''
    found = (run.result() or {}).get('review') or {}
    decisions = run.state.get('review') or {}
    restored, decided = set(decisions.get('restored') or ()), dict(decisions.get('suggestions') or {})
    if action in ('restore', 'remove'):
        if key not in {reviews.group_key(removal) for removal in found.get('removed', ())}:
            return
        restored = restored | {key} if action == 'restore' else restored - {key}
    else:
        if key not in {suggestion['key'] for suggestion in found.get('suggestions', ())}:
            return
        decided.pop(key, None)
        if action != 'undo':
            decided[key] = action
    run.update(review={'restored': sorted(restored), 'suggestions': decided})


def _result(run):
    '''The run's result as the user's decisions on its review make it, or ``None``.'''
    result = run.result() if run.status == runs.DONE else None
    return reviews.applied(result, run.state.get('review')) if result else None


def _notices(result):
    '''What the user should know about the paper itself (``system``: since guide 0.5.1).'''
    if result.get('system') == '':
        return [_('The language model found no model of a real system in this paper. Check whether the paper has a '
                  'mathematical model to document.')]
    return []


def _context(request, run, message=None):
    result, targets = _result(run), []
    if run.status == runs.DONE:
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
        'unresolved': result['unresolved'] if result else [], 'notices': _notices(result) if result else [],
        'review': _review(result) if result else None,
        'targets': targets, 'own_target': any(target.pk == run.project_id for target in targets),
        'charged': load_settings().charged, 'message': message,
    }


DECISIONS = ('restore', 'remove', 'accept', 'reject', 'undo')


def _page(request, run, message=None):
    return render(request, 'mardmo_llm/run.html', _context(request, run, message), status=200)


@login_required
def run(request, project_id, run_id):
    found = runs.get(project_id, run_id)
    if found is not None and found.user_id != request.user.pk:
        raise Http404
    if not jobs.project_exists(project_id):
        # the run is stopped and deleted with its project (by its worker or the clean-up): nothing to do here.
        # An address without the project's ID, so that no link leads back to the deleted project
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
        elif action and action.partition(':')[0] in DECISIONS:
            name, __, key = action.partition(':')
            if found.status == runs.DONE:
                _decide(found, name, key)
            return redirect(f'{request.path}#review-{key}')
    except jobs.StartError as error:
        found.reload()
        return _page(request, found, str(error))
    return redirect(request.path)


def _hand_over(request, run):
    '''MaRDMO's import summary of the run's result, for the chosen project.'''
    from MaRDMO.documents import offer
    from rdmo.projects.models import Project

    from .imports import is_model_project
    result = _result(run)
    if result is None:
        return _page(request, run, _('This paper has no result to import.'))
    target = Project.objects.filter(pk=request.POST.get('project') or run.project_id).first()
    if target is None or not is_model_project(target):
        return _page(request, run, _('Choose a project of the model catalog to import into.'))
    name = _('%(file)s (read by %(model)s)') % {'file': run.state.get('file_name') or 'paper.pdf',
                                                'model': run.state['model']}
    hints = _notices(result)
    hints += [_('Left open by the import of the paper: %(problem)s') % {'problem': problem}
              for problem in result['unresolved']]
    hints += (result.get('reviewed') or {}).get('hints', [])
    run.update(handed_over=target.pk)           # from now on, answers in the project mean: imported
    document = {**result['document'], 'provenance': provenance(result, run.state)}
    return offer(request, target, document, name, hints, source=jobs.source(run))


@login_required
def deleted(request):
    '''Where the page of a run of a deleted project leads: the run is gone with its project.'''
    return render(request, 'mardmo_llm/run_deleted.html', status=410)
