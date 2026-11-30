import json
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class DisposableMediaSettingsTests(SimpleTestCase):
    def test_base_settings_use_disjoint_disposable_media_roots(self):
        script = """
import json
from pathlib import Path
from config.settings import MEDIA_ROOT, PRIVATE_MEDIA_ROOT, PRIVATE_DRAFT_MEDIA_ROOT
roots = [Path(root) for root in (MEDIA_ROOT, PRIVATE_MEDIA_ROOT, PRIVATE_DRAFT_MEDIA_ROOT)]
for root in roots:
    root.mkdir(parents=True)
    (root / 'synthetic-upload').write_bytes(b'test')
print(json.dumps(list(map(str, roots))))
"""
        result = subprocess.run(
            [sys.executable, '-c', script],
            env={
                'PATH': os.defpath, 'DJANGO_TESTING': '1', 'DJANGO_DEBUG': '1',
                'PYTHONPATH': str(settings.SRC_DIR), 'PYTHONDONTWRITEBYTECODE': '1',
            },
            capture_output=True, text=True, check=True,
        )
        roots = [Path(name) for name in json.loads(result.stdout)]
        self.assertEqual(len(set(roots)), 3)
        for root in roots:
            self.assertFalse(root.resolve().is_relative_to(settings.BASE_DIR))
            self.assertFalse(root.exists(), root)
