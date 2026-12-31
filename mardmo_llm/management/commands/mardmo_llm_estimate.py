'''What importing papers would cost: ``python manage.py mardmo_llm_estimate paper.pdf …``.

A rough estimate without the API (no key needed), per model and effort.
'''
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from mardmo_llm.config import EFFORTS, settings
from mardmo_llm.estimate import estimate


def _dollars(cost):
    return 'no price' if cost is None else f'${cost:.2f}'


class Command(BaseCommand):
    help = 'Estimate tokens and cost of importing papers, without calling the API.'

    def add_arguments(self, parser):
        parser.add_argument('pdfs', nargs='+')
        parser.add_argument('--catalog', default='mardmo-model-catalog')
        parser.add_argument('--truth', metavar='DIR', help='ground truths: their item counts replace the guess')
        parser.add_argument('--efforts', default='medium,high,xhigh')

    def handle(self, *args, **options):
        from MaRDMO import services

        config = settings()
        schema = services.schema(options['catalog'])
        efforts = [level for level in options['efforts'].split(',') if level in EFFORTS]
        totals = {(model, effort): 0.0 for model in config.models for effort in efforts}
        for name in options['pdfs']:
            pdf = Path(name)
            items = None
            truth = Path(options['truth'] or '') / f'{pdf.stem}.json'
            if options['truth'] and truth.exists():
                items = len(json.loads(truth.read_text(encoding='utf-8'))['items'])
            for effort in efforts:
                guess = estimate(pdf, schema, effort, items=items,
                                 review_passes=config.review_passes if config.review else 0)
                costs = {model: guess.cost(model, config.price(model)) for model in config.models}
                listed = ', '.join(f'{model} {_dollars(cost)}' for model, cost in costs.items())
                self.stdout.write(f'{pdf.stem} ({guess.pages} pages, {guess.items} items) {effort}: {listed}')
                for model, cost in costs.items():
                    previous = totals[(model, effort)]
                    totals[(model, effort)] = None if None in (previous, cost) else previous + cost
        self.stdout.write('total:')
        for (model, effort), cost in totals.items():
            self.stdout.write(f'  {model} {effort}: {_dollars(cost)}')
        self.stdout.write('A rough estimate (see mardmo_llm/estimate.py); the benchmark records the real usage.')
