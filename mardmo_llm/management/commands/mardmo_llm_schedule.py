'''manage.py mardmo_llm_schedule: create (or update) the nightly clean-up of the import of papers.'''
from django.core.management.base import BaseCommand

from mardmo_llm import jobs


class Command(BaseCommand):
    help = ("Create (or update) django-q's nightly schedule 'mardmo_llm clean up' for this site's qcluster: it "
            'deletes the runs of deleted projects and results after their 7 days. Run once when installing.')

    def handle(self, *args, **options):
        schedule, created = jobs.schedule_clean_up()
        when = schedule.next_run.strftime('%Y-%m-%d %H:%M')
        self.stdout.write(f"{'Created' if created else 'Updated'} the schedule '{schedule.name}' of the cluster "
                          f"'{schedule.cluster}': daily, next run {when}.")
