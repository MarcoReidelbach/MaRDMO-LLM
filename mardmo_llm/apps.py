from django.apps import AppConfig, apps


class MaRDMOLLMConfig(AppConfig):
    name = 'mardmo_llm'
    verbose_name = 'MaRDMO-LLM'

    def ready(self):
        from django.db.models.signals import post_migrate

        from . import checks  # noqa: F401  (registers the checks)
        # post_migrate is sent only for apps with models (the add-on has none): django-q's is the one
        if apps.is_installed('django_q'):
            post_migrate.connect(_schedule_clean_up, sender=apps.get_app_config('django_q'),
                                 dispatch_uid='mardmo_llm.schedule_clean_up')


def _schedule_clean_up(**kwargs):
    from .jobs import schedule_clean_up
    schedule_clean_up()
