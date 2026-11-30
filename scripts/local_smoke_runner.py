"""Populate required reference data in the fast model-derived test database."""
from django.core.management import call_command

from config.test_runner import KidsMapTestRunner


class LocalSmokeRunner(KidsMapTestRunner):
    def setup_databases(self, **kwargs):
        config = super().setup_databases(**kwargs)
        call_command('seed_catalog_taxonomy', verbosity=0)
        return config
