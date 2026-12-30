'''The benchmark: ``python manage.py mardmo_llm_benchmark --papers DIR --truth DIR --out DIR``.

Every paper with a PDF and a ground truth is imported with every model
and effort level (``--runs`` times each) and scored; the table is
``<out>/benchmark.csv``.  ``--replay DIR`` runs from recordings (one per
run: ``<paper>.<model>.<effort>.<run>.json``), without an API key.
``--identifiers`` names the papers (``{"<name>": "doi:10.…"}``, by default
``identifiers.json`` next to the folder of the ground truths).
'''
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from mardmo_llm import pipeline
from mardmo_llm.benchmark import builtin_example, papers, run_benchmark, run_name
from mardmo_llm.cli import backend, publication
from mardmo_llm.config import settings


class Command(BaseCommand):
    help = 'Compare models and effort levels on papers with a ground truth.'

    def add_arguments(self, parser):
        parser.add_argument('--papers', required=True, metavar='DIR', help='the PDFs (<name>.pdf)')
        parser.add_argument('--truth', required=True, metavar='DIR', help='the ground truths (<name>.json)')
        parser.add_argument('--identifiers', metavar='JSON',
                            help='the identifier of every paper (default: identifiers.json next to the truth folder)')
        parser.add_argument('--neutral', metavar='DIR',
                            help='neutral lists (<name>.json): paper content the truth leaves out')
        parser.add_argument('--out', required=True, metavar='DIR')
        parser.add_argument('--catalog', default='mardmo-model-catalog')
        parser.add_argument('--models', help='comma-separated (default: the default model)')
        parser.add_argument('--efforts', help='comma-separated (default: the default effort)')
        parser.add_argument('--runs', type=int, default=1)
        parser.add_argument('--only', help='comma-separated paper names')
        parser.add_argument('--replay', metavar='DIR')
        parser.add_argument('--record', metavar='DIR')
        parser.add_argument('--yes', action='store_true', help='do not ask before calling the API')

    def _publications(self, options, found, services):
        '''``{paper: publication}`` of the papers *found*, looked up once each.'''
        path = Path(options['identifiers'] or Path(options['truth']).resolve().parent / 'identifiers.json')
        if not path.exists():
            raise CommandError(f'{path} does not exist: it names the identifier of every paper')
        identifiers = json.loads(path.read_text(encoding='utf-8'))
        missing = sorted(set(found) - set(identifiers))
        if missing:
            raise CommandError(f'{path} has no identifier of {", ".join(missing)}')
        return {name: publication(identifiers[name], services, options['catalog']) for name in found}

    def handle(self, *args, **options):
        from MaRDMO import services

        config = settings()
        found = papers(options['papers'], options['truth'])
        if options['only']:
            wanted = set(options['only'].split(','))
            found = {name: paths for name, paths in found.items() if name in wanted}
        if not found:
            raise CommandError('no paper has both a PDF and a ground truth')
        named = self._publications(options, found, services)
        models = [config.model(name) for name in (options['models'] or config.default).split(',')]
        efforts = [config.effort_level(level) for level in (options['efforts'] or config.effort).split(',')]
        cases = [(name, pdf, truth, model, effort, number)
                 for name, (pdf, truth) in found.items() for model in models for effort in efforts
                 for number in range(1, options['runs'] + 1)]
        self.stdout.write(f'{len(cases)} runs: {len(found)} papers × {len(models)} models × '
                          f'{len(efforts)} efforts × {options["runs"]}')
        if not options['replay'] and not options['yes']:
            if config.base_url:
                self.stdout.write(f'This calls {config.base_url} ({", ".join(models)}).')
            else:
                self.stdout.write('This calls the Claude API and costs money; mardmo_llm_estimate says how much.')
            if input('Go on? [y/N] ').strip().lower() != 'y':
                return

        def extract(pdf, model, effort, paper, number):
            name = run_name(paper, model, effort, number)
            return pipeline.run(pdf, options['catalog'], services, backend(options, name), named[paper],
                                model=model, effort=effort, example=builtin_example(),
                                log=lambda text: self.stdout.write(f'  · {text}'))

        score = getattr(services, 'score', None)
        if score is None:
            self.stdout.write('This MaRDMO cannot score (no services.score, before 0.9.0): the results are kept '
                              'unscored; mardmo_llm_score scores them later.')
        rows = run_benchmark(cases, extract, score, options['out'], log=self.stdout.write,
                             neutral_dir=options['neutral'])
        failed = sum(1 for row in rows if row['error'])
        self.stdout.write(f'done: {len(rows) - failed} runs, {failed} failed; {Path(options["out"]) / "benchmark.csv"}')
