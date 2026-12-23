from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings


@override_settings(ROOT_URLCONF="config.shared_urls")
class PortalAssetTests(SimpleTestCase):
    def test_asset_types_ignore_incorrect_system_associations(self):
        with TemporaryDirectory() as root, self.settings(DIST=Path(root)):
            assets = Path(root) / "assets"
            assets.mkdir()
            for name, expected in [
                ("index.js", "application/javascript"),
                ("worker.mjs", "application/javascript"),
                ("index.css", "text/css"),
                ("other.txt", "text/plain"),
            ]:
                with self.subTest(name=name):
                    (assets / name).write_bytes(b"test")
                    with patch("mimetypes.guess_type", return_value=("text/plain", None)):
                        response = self.client.get("/assets/" + name)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(b"".join(response.streaming_content), b"test")
                    self.assertEqual(response["Content-Type"], expected)
