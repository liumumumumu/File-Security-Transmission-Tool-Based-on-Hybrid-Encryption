import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from crypto_service import main


class ImportFileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.private = Path(directory.name, "private_key.pem")
        self.public = Path(directory.name, "public_key.pem")
        config = patch.multiple(main, KEY_DIR=directory.name,
                                PRIVATE_KEY_FILE=str(self.private), PUBLIC_KEY_FILE=str(self.public))
        config.start()
        self.addCleanup(config.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def upload(self, data):
        return self.client.post("/key/import-file", content=data,
                                headers={"Content-Type": "application/octet-stream"})

    def test_upload_persists_key_pair(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        response = self.upload(pem)
        self.assertEqual(response.status_code, 200)
        expected = main.derive_public_key_from_private_key(key)
        self.assertEqual(response.json(), {"success": "true", "publicKey": expected.decode()})
        self.assertEqual(self.public.read_bytes(), expected)
        self.assertEqual(main.derive_public_key_from_private_key(main.load_private_key()), expected)

    def test_paths_are_rejected_without_opening_files(self):
        for path in ("../other.pem", str(self.private), "key.pem"):
            with self.subTest(path=path), patch("builtins.open") as opened:
                response = self.client.post("/key/import-file", json={"path": path})
                self.assertEqual(response.status_code, 415)
                opened.assert_not_called()

    def test_invalid_uploads_leave_keys_untouched(self):
        self.private.write_bytes(b"original")
        self.public.write_bytes(b"public")
        for data, status in [(b"", 400), (b"../other.pem", 400),
                             (b"x" * (main.MAX_KEY_FILE_BYTES + 1), 413)]:
            self.assertEqual(self.upload(data).status_code, status)
            self.assertEqual(self.private.read_bytes(), b"original")
            self.assertEqual(self.public.read_bytes(), b"public")
