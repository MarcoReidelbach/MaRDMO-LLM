'''The tests in rdmo/ need RDMO and MaRDMO: they run with ``pytest --ds=tests.settings_rdmo``.'''
from django.conf import settings

collect_ignore = [] if 'MaRDMO' in settings.INSTALLED_APPS else ['rdmo']
