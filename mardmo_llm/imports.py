'''"Paper (PDF)" under "Import values" of an empty project of the model catalog: upload, estimate, start.

A listed RDMO import plugin (``PROJECT_IMPORTS_LIST``), built as MaRDMO's
JSON import: RDMO hands it the requests of ``/projects/<id>/import/<key>/``
and checks the permission to import into the project.  Steps: upload and
model (:class:`PaperForm`), the estimate and the note on the provider, the
start (:func:`mardmo_llm.jobs.start`) and its confirmation.  A user who has
a run for the project finds it here again: the page of the run
(:mod:`mardmo_llm.views`) instead of a new form.
'''
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from rdmo.core.imports import handle_uploaded_file
from rdmo.projects.imports import Import

from . import jobs, runs
from .config import settings as load_settings

CATALOG = 'mardmo-model-catalog'
'''The catalog the guide covers (models; algorithms and workflows later).'''

SESSION_KEY = 'mardmo_llm_upload'
'''The uploaded paper between the estimate and the start: ``{'project', 'file', 'name', 'model'}``.'''

WAY_IN = _('A paper is imported into an existing project of the model catalog whose interview is still empty: '
           'create such a project, open it and choose "Import values" → "Paper (PDF)".')


def is_pdf(data):
    return data[:5] == b'%PDF-'


def _error(request, *errors):
    return render(request, 'core/error.html', {'title': _('Import error'), 'errors': list(errors)}, status=200)


def is_model_project(project):
    from MaRDMO.core.catalogs import catalog_of
    entry = catalog_of(project) if project is not None else None
    return entry is not None and entry.name == CATALOG


def is_empty(project):
    from MaRDMO.documents import has_answers
    return not has_answers(project)


def refusal(request, project):
    '''The error page for a *project* a paper cannot be imported into, else ``None``.'''
    if project is None:
        return _error(request, WAY_IN)
    if not is_model_project(project):
        return _error(request, _('A paper can only be imported into a project of the MaRDMO model catalog.'))
    if not is_empty(project):
        return _error(request, _('This project has answers already. A paper is imported only into a project '
                                 'whose interview is still empty.'))
    return None


def run_page(run):
    return reverse('mardmo_llm:run', kwargs={'project_id': run.project_id, 'run_id': run.id})


def shown_run(project, user):
    '''The user's run to show for *project* in place of a new form: one in progress, or a result not yet imported.

    A result handed to MaRDMO's import ("Check and import") whose project got
    answers since was most likely imported; it stays on its page (from the
    email), but the project offers a new import.  A result never handed over
    is shown even if the project got answers (typed in meanwhile): its page
    offers another empty project.
    '''
    for run in runs.of_project(project.id, user.pk):
        if run.status in (runs.QUEUED, runs.RUNNING, runs.CANCELLING, runs.INTERRUPTED, runs.FAILED):
            return run
        if run.status == runs.DONE and (not run.state.get('handed_over') or is_empty(project)):
            return run
    return None


class PaperInput(forms.FileInput):
    '''The file field with a translated button and the chosen file's name (the browser's button is in its language).'''
    template_name = 'mardmo_llm/widgets/paper_input.html'


class PaperForm(forms.Form):
    '''The paper and the model of the run.'''

    uploaded_file = forms.FileField(label=_('Paper (PDF)'),
                                    widget=PaperInput(attrs={'accept': '.pdf,application/pdf'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config = load_settings()
        if len(self.config.models) > 1:
            self.fields['model'] = forms.ChoiceField(label=_('Model'), initial=self.config.default, required=False,
                                                     choices=[(model, model) for model in self.config.models])

    def clean_uploaded_file(self):
        uploaded = self.cleaned_data['uploaded_file']
        if uploaded.size > self.config.max_size:
            raise ValidationError(_('The file is larger than %(size)d MB.') % {'size': self.config.max_size // 2 ** 20})
        head = uploaded.read(5)
        uploaded.seek(0)
        if not is_pdf(head):
            raise ValidationError(_('The file is no PDF.'))
        return uploaded

    def model(self):
        return self.cleaned_data.get('model') or self.config.default


def estimate(path, model):
    '''What the page says before the start: pages, tokens and cost (``None``: no price known).'''
    from MaRDMO import services

    from .estimate import estimate as rough
    config = load_settings()
    found = rough(path, services.schema(CATALOG), config.effort_level(), jobs.example(config))
    return {'pages': found.pages, 'tokens': found.input_tokens + found.cached_tokens + found.output_tokens,
            'cost': found.cost(model, config.price(model)), 'charged': config.charged}


def provider():
    '''Where the paper goes, for the note on the form.'''
    config = load_settings()
    return config.base_url or 'Anthropic (Claude API)'


class PaperImport(Import):
    '''"Paper (PDF)" under "Import values" of a project.

    RDMO's own upload of a file asks every plugin whether it knows the file
    (:meth:`check`): a PDF is refused there (:meth:`process`) with the way in.
    '''

    accept = {'application/pdf': ['.pdf']}

    def check(self):
        try:
            with open(self.file_name, 'rb') as file:
                return is_pdf(file.read(5))
        except OSError:
            return False

    def process(self):
        raise ValidationError([WAY_IN])

    # the plugin's own pages

    def _form_page(self, form):
        config = load_settings()
        return render(self.request, 'mardmo_llm/import_form.html', {
            'project': self.current_project, 'form': form, 'max_size': max(1, config.max_size // 2 ** 20),
        }, status=200)

    def render(self):
        project = self.current_project
        if project is not None:
            run = shown_run(project, self.request.user)
            if run is not None:
                return redirect(run_page(run))
        refused = refusal(self.request, project)
        if refused is not None:
            return refused
        stored = self.request.session.get(SESSION_KEY)
        if stored and stored.get('project') == project.id and Path(stored['file']).is_file():
            return self._estimate_page(stored)          # again, e.g. after a change of the page's language
        return self._form_page(PaperForm())

    def _estimate_page(self, stored):
        return render(self.request, 'mardmo_llm/import_estimate.html', {
            'project': self.current_project, 'file_name': stored['name'], 'model': stored['model'],
            'estimate': estimate(stored['file'], stored['model']), 'provider': provider(),
        }, status=200)

    def submit(self):
        project = self.current_project
        refused = refusal(self.request, project)
        if refused is not None:
            return refused
        if 'cancel' in self.request.POST:
            self._forget()
            return redirect('project', project.id)
        if self.request.POST.get('step') == 'start':
            return self._start()
        form = PaperForm(self.request.POST, self.request.FILES)
        if not form.is_valid():
            return self._form_page(form)
        self._forget()
        uploaded = form.cleaned_data['uploaded_file']
        file = handle_uploaded_file(uploaded)
        stored = {'project': project.id, 'file': file, 'name': uploaded.name, 'model': form.model()}
        self.request.session[SESSION_KEY] = stored
        return self._estimate_page(stored)

    def _forget(self):
        stored = self.request.session.pop(SESSION_KEY, None)
        if stored:
            Path(stored['file']).unlink(missing_ok=True)

    def _start(self):
        project = self.current_project
        stored = self.request.session.get(SESSION_KEY)
        if not stored or stored.get('project') != project.id or not Path(stored['file']).is_file():
            return _error(self.request, _('The uploaded paper could not be found any more. Please upload it again.'))
        try:
            run = jobs.start(project.id, project.title, self.request.user, Path(stored['file']).read_bytes(),
                             CATALOG, model=stored['model'], language=translation.get_language() or 'en',
                             file_name=stored['name'])
        except jobs.StartError as error:
            return _error(self.request, str(error))
        finally:
            self._forget()
        return render(self.request, 'mardmo_llm/import_started.html', {
            'project': project, 'run': run, 'position': jobs.queue_position(run), 'page': run_page(run),
        }, status=200)
