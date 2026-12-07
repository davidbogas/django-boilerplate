import logging
import os

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('config')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
# - namespace='CELERY' means all celery-related configuration keys
#   should have a `CELERY_` prefix.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django apps.
app.autodiscover_tasks()


@after_setup_logger.connect
@after_setup_task_logger.connect
def mail_admins_on_errors(logger, **kwargs):
    """
    Failed tasks (and other worker errors) are emailed to ADMINS, like the views'
    errors (LOGGING in settings). Added to the loggers the worker sets up: a
    'celery' logger in LOGGING would write to the stderr that Celery redirects
    to its own logging, and nothing would show.
    """
    from django.utils.log import AdminEmailHandler, RequireDebugFalse
    handler = AdminEmailHandler()
    handler.setLevel(logging.ERROR)
    handler.addFilter(RequireDebugFalse())
    logger.addHandler(handler)


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}') 