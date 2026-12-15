'''Score kept benchmark results again: ``python manage.py mardmo_llm_score --out DIR --truth DIR``.

For results of a MaRDMO that could not score, and after a change of the
scorer.  Needs a MaRDMO with ``services.score`` (0.9.0 or later).
'''
from django.core.management.base import BaseCommand, CommandError

from mardmo_llm.benchmark import rescore


class Command(BaseCommand):
    help = 'Score the kept results of a benchmark (again) and write its table anew.'

    def add_arguments(self, parser):
        parser.add_argument('--out', required=True, metavar='DIR', help='the results of mardmo_llm_benchmark')
        parser.add_argument('--truth', required=True, metavar='DIR', help='the ground truths (<name>.json)')
        parser.add_argument('--neutral', metavar='DIR',
                            help='neutral lists (<name>.json): paper content the truth leaves out')

    def handle(self, *args, **options):
        from MaRDMO import services

        if not hasattr(services, 'score'):
            raise CommandError('this MaRDMO cannot score: services.score comes with MaRDMO 0.9.0')
        rows = rescore(options['out'], options['truth'], services.score, log=self.stdout.write,
                       neutral_dir=options['neutral'])
        self.stdout.write(f'{sum(1 for row in rows if not row["error"])} results scored')
