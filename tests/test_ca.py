import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

from step_ca.runtime import FILES, prepare
from tools.initialize_ca import initialize


class CertificateAuthorityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(prefix="lan-ca-tests-")
        cls.base = Path(cls.fixture.name)
        cls.password = cls.base / "root-password"
        cls.password.write_text("test-only-root-password\n")
        cls.generated = cls.base / "generated"
        cls.fingerprint = initialize(cls.generated, cls.password)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.work = tempfile.TemporaryDirectory(prefix="lan-ca-case-")
        self.addCleanup(self.work.cleanup)
        self.directory = Path(self.work.name)
        self.source = self.directory / "import"
        shutil.copytree(self.generated / "import", self.source)
        self.state = self.directory / "data/step"

    def test_generated_bundle_has_valid_chain_and_excludes_root_secrets(self):
        self.assertEqual(
            {p.relative_to(self.source).as_posix() for p in self.source.rglob("*") if p.is_file()}, FILES,
        )
        root_key = (self.generated / "offline/root_ca_key").read_bytes()
        for path in self.source.rglob("*"):
            if path.is_file():
                self.assertNotEqual(path.read_bytes(), root_key)
                self.assertNotIn(b"test-only-root-password", path.read_bytes())
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertTrue(prepare(self.state, self.source))  # Includes real OpenSSL verification.
        self.assertEqual(len(self.fingerprint), 64)

    def test_restart_and_copied_backup_preserve_identity_and_database(self):
        prepare(self.state, self.source)
        (self.state / "db/persistence-marker").write_bytes(os.urandom(64))
        before = self.hashes(self.state)
        # An obsolete or damaged transfer directory must never replace an existing CA.
        (self.source / "certs/root_ca.crt").write_text("stale transfer")
        self.assertFalse(prepare(self.state, self.source))
        self.assertEqual(before, self.hashes(self.state))
        restored = self.directory / "restored/step"
        shutil.copytree(self.state, restored)
        self.assertFalse(prepare(restored, self.directory / "missing-import"))
        self.assertEqual(before, self.hashes(restored))

    def test_missing_import_does_not_generate_another_ca(self):
        with self.assertRaisesRegex(ValueError, "No CA installed"):
            prepare(self.state, self.directory / "missing-import")
        self.assertFalse(self.state.exists())

    def test_extra_root_key_is_rejected(self):
        shutil.copyfile(self.generated / "offline/root_ca_key", self.source / "secrets/root_ca_key")
        with self.assertRaisesRegex(ValueError, "Unexpected CA file"):
            prepare(self.state, self.source)
        self.assertFalse(self.state.exists())

    def test_symlinked_import_file_is_rejected(self):
        certificate = self.source / "certs/root_ca.crt"
        certificate.unlink()
        certificate.symlink_to(self.generated / "offline/root_ca.crt")
        with self.assertRaisesRegex(ValueError, "Symbolic links"):
            prepare(self.state, self.source)

    def test_wrong_password_does_not_commit_partial_import(self):
        (self.source / "secrets/password").write_text("wrong password\n")
        with self.assertRaisesRegex(ValueError, "validation failed"):
            prepare(self.state, self.source)
        self.assertFalse(self.state.exists())
        self.assertEqual(list(self.state.parent.iterdir()), [])

    def test_root_key_cannot_be_used_as_intermediate(self):
        shutil.copyfile(self.generated / "offline/root_ca_key", self.source / "secrets/intermediate_ca_key")
        shutil.copyfile(self.password, self.source / "secrets/password")
        shutil.copyfile(self.source / "certs/root_ca.crt", self.source / "certs/intermediate_ca.crt")
        with self.assertRaisesRegex(ValueError, "differ from the root key"):
            prepare(self.state, self.source)

    def test_database_outside_persistent_storage_is_rejected(self):
        path = self.source / "config/ca.json"
        config = json.loads(path.read_text())
        config["db"]["dataSource"] = "/tmp/db"
        path.write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "persistent"):
            prepare(self.state, self.source)

    def test_damaged_existing_state_is_never_replaced(self):
        prepare(self.state, self.source)
        (self.state / "config/ca.json").unlink()
        before = self.hashes(self.state)
        with self.assertRaisesRegex(ValueError, "Missing CA files"):
            prepare(self.state, self.source)
        self.assertEqual(before, self.hashes(self.state))

    def test_existing_generation_directory_is_never_replaced(self):
        before = self.hashes(self.generated)
        with self.assertRaisesRegex(ValueError, "already exists"):
            initialize(self.generated, self.password)
        self.assertEqual(before, self.hashes(self.generated))

    def test_empty_root_password_is_rejected(self):
        empty = self.directory / "empty-password"
        empty.touch()
        with self.assertRaisesRegex(ValueError, "nonempty"):
            initialize(self.directory / "new-ca", empty)

    def test_invalid_dns_cannot_reach_certificate_generation(self):
        with self.assertRaisesRegex(ValueError, "DNS name"):
            initialize(self.directory / "new-ca", self.password, "bad/name")

    def test_intermediate_has_required_ca_constraints(self):
        details = subprocess.check_output([
            "openssl", "x509", "-in", str(self.source / "certs/intermediate_ca.crt"), "-noout", "-text",
        ]).decode()
        self.assertIn("CA:TRUE, pathlen:0", details)
        self.assertIn("Certificate Sign, CRL Sign", details)

    @staticmethod
    def hashes(directory):
        return {
            p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()
        }


if __name__ == "__main__":
    unittest.main()
