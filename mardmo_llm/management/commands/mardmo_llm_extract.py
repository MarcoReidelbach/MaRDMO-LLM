'''Import a paper with Claude: ``python manage.py mardmo_llm_extract paper.pdf --identifier doi:10.…``.

Writes the result (documentation, provenance, usage) as JSON; with
``--truth`` it is scored, with ``--owner`` it is written into a new
MaRDMO project of that user.  ``--replay DIR`` runs from a recording,
without an API key.
'''
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from mardmo_llm import pipeline
from mardmo_llm.backends import BackendError
from mardmo_llm.cli import add_backend_arguments, backend, publication
from mardmo_llm.loop import PassError


def worked_example(value):
    '''The worked example of ``--example``: builtin (the guide's own), none, or a documentation file.'''
    from mardmo_llm.benchmark import as_example, builtin_example

    if value == 'builtin':
        return builtin_example()
    if value in ('none', '', None):
        return None
    return as_example(json.loads(Path(value).read_text(encoding='utf-8')))


class Command(BaseCommand):
    help = 'Import a paper (PDF) as a MaRDMO documentation with Claude.'

    def add_arguments(self, parser):
        parser.add_argument('pdf')
        parser.add_argument('--identifier', required=True, metavar='ID',
                            help='the paper: doi:…, arxiv:…, zbmath:… or zenodo:…')
        parser.add_argument('--catalog', default='mardmo-model-catalog')
        add_backend_arguments(parser)
        parser.add_argument('--example', metavar='JSON', default='builtin',
                            help='a documentation to show as worked example (default: builtin, the example of the '
                                 'guide; none: no example)')
        parser.add_argument('--out', metavar='JSON', help='where the result goes (default: <pdf>.result.json)')
        parser.add_argument('--truth', metavar='JSON', help='score the result against this documentation')
        parser.add_argument('--neutral', metavar='DIR',
                            help='neutral lists (<name>.json, name of the PDF): paper content the truth leaves out')
        parser.add_argument('--owner', metavar='USERNAME', help='write the result into a new project of this user')

    def handle(self, *args, **options):
        from MaRDMO import services

        from mardmo_llm.benchmark import scored

        pdf = Path(options['pdf'])
        if not pdf.exists():
            raise CommandError(f'{pdf} does not exist')
        example = worked_example(options['example'])
        named = publication(options['identifier'], services, options['catalog'])
        self.stdout.write(f'{named["id"]}: {named["title"] or "(no title known)"}')
        try:
            result = pipeline.run(pdf, options['catalog'], services, backend(options, pdf.stem), named,
                                  model=options['model'], effort=options['effort'], example=example,
                                  log=lambda text: self.stdout.write(f'· {text}'))
        except (PassError, BackendError, ValueError) as error:
            raise CommandError(str(error)) from error
        if options['truth']:
            result['score'] = scored(result, pdf.stem, options['truth'], services.score, options['neutral'])
            total = result['score']
            self.stdout.write(f'items F1 {total["items"]["total"]["f1"]}, facts F1 {total["facts"]["total"]["f1"]}, '
                              f'symbols F1 {total["symbols"]["f1"]}, texts {total["texts"]["similarity"]}')
        out = Path(options['out'] or pdf.with_suffix('.result.json'))
        out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
        self.stdout.write(pipeline.summary(result))
        self.stdout.write(f'result: {out}')
        if options['owner']:
            project = self._write(services, options['catalog'], result, options['owner'], pdf.stem)
            self.stdout.write(f'written into the project {project.pk} "{project.title}"')

    def _write(self, services, catalog, result, username, name):
        '''A new project of *catalog* for *username* with the result (only a MaRDMO catalog is accepted).'''
        from django.contrib.auth import get_user_model
        from django.contrib.sites.models import Site
        from MaRDMO.core.catalogs import catalogs
        from rdmo.projects.models import Membership, Project
        from rdmo.questions.models import Catalog

        entry = catalogs().get(catalog)
        if entry is None or not entry.documents:
            raise CommandError(f'{catalog!r} is no documenting catalog of MaRDMO')
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError(f'there is no user {username!r}')
        project = Project.objects.create(title=f'{name} (imported with {result["model"]})',
                                         catalog=Catalog.objects.get(uri=entry.uri),
                                         site=Site.objects.get_current())
        Membership.objects.create(project=project, user=user, role='owner')
        try:
            services.write(project, result['document'])
        except Exception:
            project.delete()
            raise
        return project
