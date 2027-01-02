'''"Paper (PDF)" in RDMO's export and import area of an empty project of the model catalog: upload, estimate, start.

An RDMO 3 import plugin, built as MaRDMO's import of documents
(``MaRDMO.documents.DocumentImport``): RDMO hands it the requests of its API
for the import (``/api/v1/projects/projects/<id>/imports/<key>/``:
:meth:`PaperImport.render` for GET, :meth:`PaperImport.submit` for POST) and
checks the permission to import into the project.  The answers are HTML shown
in RDMO's import step (:class:`~rdmo.core.plugins.PluginResponse`).  Steps:
the paper and its identifier (:class:`PaperForm`), the publication found
(:mod:`mardmo_llm.paper`) with the estimate and the note on the provider,
then the start (:func:`mardmo_llm.jobs.start`), which
goes on to the page of the run (:mod:`mardmo_llm.views`).  A user who has a
run for the project finds it here again: the page of the run instead of a
new form.

A PDF dropped on RDMO's own upload is not taken (the plugin has no
``check`` and ``upload``): a paper is read by a language model only for who
chose this import.
'''
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from rdmo.core.imports import handle_uploaded_file
from rdmo.core.plugins import PluginResponse
from rdmo.projects.imports import Import

from . import jobs, paper, runs
from .config import settings as load_settings

CATALOG = 'mardmo-model-catalog'
'''The catalog the guide covers (models; algorithms and workflows later).'''

SESSION_KEY = 'mardmo_llm_upload'
'''The uploaded paper between the estimate and the start: ``{'project', 'file', 'name', 'model', 'publication',
'check'}`` (:func:`mardmo_llm.paper.look_up` and :func:`mardmo_llm.paper.compare`).'''

WAY_IN = _('A paper is imported into an existing project of the model catalog whose questionnaire is still empty: '
           'create such a project, open it and choose "Paper (PDF)" under "Export / Import".')


def is_pdf(data):
    return data[:5] == b'%PDF-'


def is_model_project(project):
    from MaRDMO.core.catalogs import catalog_of
    entry = catalog_of(project) if project is not None else None
    return entry is not None and entry.name == CATALOG


def is_empty(project):
    from MaRDMO.documents import has_answers
    return not has_answers(project)


def refusal(project):
    '''Why a paper cannot be imported into *project* (a list of texts, empty if it can).'''
    if project is None:
        return [WAY_IN]
    if not is_model_project(project):
        return [_('A paper can only be imported into a project of the MaRDMO model catalog.')]
    if not is_empty(project):
        return [_('This project has answers already. A paper is imported only into a project '
                  'whose questionnaire is still empty.')]
    return []


def run_page(run):
    return reverse('mardmo_llm:run', kwargs={'project_id': run.project_id, 'run_id': run.id})


def shown_run(project, user):
    '''The user's run to show for *project* in place of a new form: one in progress, or a result not yet imported.

    A result handed to MaRDMO's import ("Show summary") whose project got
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


class IdentifierForm(forms.Form):
    '''The identifier of the paper; cleaned, it is ``(scheme, identifier)``.'''

    identifier = forms.CharField(label=_('Identifier of the paper'), max_length=500)

    def clean_identifier(self):
        return paper.clean(self.cleaned_data['identifier'])


class PaperForm(IdentifierForm):
    '''The paper, its identifier and the model of the run.'''

    uploaded_file = forms.FileField(label=_('Paper (PDF)'))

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

    def chosen_model(self):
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
    '''"Paper (PDF)" in RDMO's export and import area of a project whose questionnaire is empty.

    The paper and its identifier come from the plugin's form; the
    publication found and the estimate follow.
    RDMO offers it only where it can be used (:attr:`update`), and not in
    the project list: a paper needs an existing project.
    '''

    create = False

    label = _('Paper (PDF)')
    description = _('Import the models of a paper, read by a language model, into the project, whose '
                    'questionnaire must be empty.')

    @property
    def update(self):
        '''Whether RDMO lists the import for the project: it is empty, of the model catalog, or has a run to show.

        The import's own page (its address has the key) stays there for any
        project: it says why, e.g. when answers were typed in meanwhile.
        '''
        match = getattr(self.request, 'resolver_match', None)
        if match is not None and 'key' in match.kwargs:
            return True
        project = self.current_project
        return project is not None and (not refusal(project) or shown_run(project, self.request.user) is not None)

    @property
    def response(self):
        return PluginResponse(self)

    def _html(self, template, context):
        return self.response.html(template, {'project': self.current_project, **context})

    def _refused(self, errors):
        return self._html('mardmo_llm/import_error.html', {'errors': errors})

    # the import's step

    def _form(self, form):
        config = load_settings()
        return self._html('mardmo_llm/import_form.html', {
            'form': form, 'max_size': max(1, config.max_size // 2 ** 20),
        })

    def _estimate(self, stored, form=None, unconfirmed=False):
        config = load_settings()
        publication = stored['publication']
        return self._html('mardmo_llm/import_estimate.html', {
            'file_name': stored['name'], 'model': stored['model'],
            'models': config.models if len(config.models) > 1 else [],
            'estimate': estimate(stored['file'], stored['model']), 'provider': provider(),
            'publication': publication, 'identifier': paper.text(publication), 'check': stored['check'],
            'recognised': paper.recognised(stored['check']), 'unconfirmed': unconfirmed,
            'form': form or IdentifierForm(initial={'identifier': paper.text(publication)}),
        })

    def _stored(self):
        '''The session's paper waiting for the start in this project, or ``None``.'''
        stored = self.request.session.get(SESSION_KEY)
        if (stored and stored.get('project') == self.current_project.id and 'publication' in stored
                and Path(stored['file']).is_file()):
            return stored
        return None

    def render(self):
        project = self.current_project
        if project is not None:
            run = shown_run(project, self.request.user)
            if run is not None:
                self._forget()
                return self.response.redirect(run_page(run))
        refused = refusal(project)
        if refused:
            return self._refused(refused)
        stored = self._stored()
        if stored:
            return self._estimate(stored)          # again, e.g. after a change of the page's language
        return self._form(PaperForm())

    def submit(self):
        if 'cancel' in self.request.POST:
            self._forget()
            return self.response.cancel()
        refused = refusal(self.current_project)
        if refused:
            return self._refused(refused)
        step = self.request.POST.get('step')
        if step == 'start':
            return self._start()
        if step == 'model':
            stored = self._stored()
            if stored is None:
                return self._lost()
            model = self.request.POST.get('model')
            if model in load_settings().models:
                stored['model'] = model
                self.request.session[SESSION_KEY] = stored
            return self._estimate(stored)
        if step == 'identifier':
            stored = self._stored()
            if stored is None:
                return self._lost()
            form = IdentifierForm(self.request.POST)
            if not form.is_valid():
                return self._estimate(stored, form)
            stored.update(self._publication(stored['file'], form))
            self.request.session[SESSION_KEY] = stored
            return self._estimate(stored)
        form = PaperForm(self.request.POST, self.request.FILES)
        if not form.is_valid():
            return self._form(form)
        uploaded = form.cleaned_data['uploaded_file']
        file = handle_uploaded_file(uploaded)
        return self._estimate(self._keep(file, uploaded.name, form.chosen_model(), self._publication(file, form)))

    def _publication(self, file, form):
        '''The publication the user named in *form*, and whether the PDF *file* shows it.'''
        publication = paper.look_up(*form.cleaned_data['identifier'], jobs.services(), CATALOG)
        return {'publication': publication, 'check': paper.compare(file, publication)}

    def _keep(self, file, name, model, publication):
        self._forget()
        stored = {'project': self.current_project.id, 'file': file, 'name': name, 'model': model, **publication}
        self.request.session[SESSION_KEY] = stored
        return stored

    def _forget(self):
        stored = self.request.session.pop(SESSION_KEY, None)
        if stored:
            Path(stored['file']).unlink(missing_ok=True)

    def _lost(self):
        self._forget()
        return self._refused([_('The uploaded paper could not be found any more. Please upload it again.')])

    def _start(self):
        project = self.current_project
        stored = self._stored()
        if stored is None:
            return self._lost()
        if not paper.recognised(stored['check']) and 'confirmed' not in self.request.POST:
            return self._estimate(stored, unconfirmed=True)
        try:
            run = jobs.start(project.id, project.title, self.request.user, Path(stored['file']).read_bytes(),
                             CATALOG, model=stored['model'], language=translation.get_language() or 'en',
                             file_name=stored['name'], publication=stored['publication'])
        except jobs.StartError as error:
            return self._refused([str(error)])
        finally:
            self._forget()
        return self.response.redirect(run_page(run))
