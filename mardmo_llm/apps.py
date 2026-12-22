from django.apps import AppConfig


class MaRDMOLLMConfig(AppConfig):
    name = 'mardmo_llm'
    verbose_name = 'MaRDMO-LLM'

    def ready(self):
        from . import checks  # noqa: F401  (registers the checks)
        # the folder of a run whose result MaRDMO imported is deleted at once
        try:
            from MaRDMO.signals import document_imported
        except ImportError:                     # a MaRDMO without the signal: the nightly clean-up deletes it
            return
        from .jobs import imported
        document_imported.connect(imported, dispatch_uid='mardmo_llm.imported')
