from django.apps import AppConfig


class MaRDMOLLMConfig(AppConfig):
    name = 'mardmo_llm'
    verbose_name = 'MaRDMO-LLM'

    def ready(self):
        from . import checks  # noqa: F401  (registers the checks)
