'''The email at the end of a run: done or failed, with a link to the run's page; nothing from the paper.

And a short one when the run's project was deleted (the run is deleted with it, so no link).

Sent with RDMO's email settings (``EMAIL_*``, ``DEFAULT_FROM_EMAIL``), as its
invitations, in the language the run was started in.  A user without an
email address finds the run on the project's page.
'''
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import NoReverseMatch, reverse
from django.utils import translation

from . import runs

logger = logging.getLogger(__name__)


def link(run):
    '''The address of the run's page, from the site's domain (``None`` if the add-on's URLs are not included).'''
    try:
        path = reverse('mardmo_llm:run', kwargs={'project_id': run.project_id, 'run_id': run.id})
    except NoReverseMatch:
        return None
    scheme = 'http' if settings.DEBUG else 'https'
    return f'{scheme}://{Site.objects.get_current().domain}{path}'


def run_ended(run):
    '''Send the email on *run*, which is done or failed; returns whether one was sent.'''
    status = run.state['status']
    if status not in (runs.DONE, runs.FAILED):
        return False
    return _send(run, status, {'link': link(run), 'kept_until': run.kept_until})


def project_deleted(run):
    '''Send the short email that *run* was stopped (or its result deleted) because its project was deleted.'''
    return _send(run, 'deleted', {'done': run.state['status'] == runs.DONE})


def _send(run, name, extra):
    user = get_user_model().objects.filter(pk=run.user_id).first()
    if user is None or not user.email:
        return False
    context = {'run': run, 'state': run.state, 'user': user, **extra}
    with translation.override(run.state.get('language') or settings.LANGUAGE_CODE):
        subject = render_to_string(f'mardmo_llm/email/run_{name}_subject.txt', context)
        body = render_to_string(f'mardmo_llm/email/run_{name}.txt', context)
    try:
        send_mail(' '.join(subject.split()), body, None, [user.email])
    except Exception:                           # noqa: BLE001 (the run's page shows the result anyway)
        logger.exception('mardmo_llm: no email on %r', run)
        return False
    return True
