from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        from core.services import attachments  # noqa: F401  deletes files with messages
