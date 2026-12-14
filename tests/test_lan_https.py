from pathlib import Path
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lan_https.runtime import apply_generation, candidate, domain_and_routes, source_file, upstream_url


class LanHttpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(prefix="lan-https-tests-")
        cls.base = Path(cls.fixture.name)

        def openssl(*arguments):
            subprocess.run(["openssl", *map(str, arguments)], check=True, capture_output=True)

        openssl("req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                "-subj", "/CN=Disposable test root", "-addext", "basicConstraints=critical,CA:TRUE",
                "-keyout", cls.base / "root.key", "-out", cls.base / "root.crt")
        extensions = cls.base / "leaf.ext"
        extensions.write_text(
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage=serverAuth\nsubjectAltName=DNS:*.test-home.duckdns.org\n"
        )
        for index in (1, 2):
            openssl("req", "-new", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=*.test-home.duckdns.org", "-keyout", cls.base / f"key{index}.pem",
                    "-out", cls.base / f"request{index}.csr")
            openssl("x509", "-req", "-in", cls.base / f"request{index}.csr",
                    "-CA", cls.base / "root.crt", "-CAkey", cls.base / "root.key",
                    "-set_serial", str(index), "-days", "1", "-extfile", extensions,
                    "-out", cls.base / f"certificate{index}.pem")
        cls.ca_file = cls.base / "root.crt"

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.work = tempfile.TemporaryDirectory(prefix="lan-https-case-")
        self.addCleanup(self.work.cleanup)
        self.runtime = Path(self.work.name)
        self.options = {"routes": [{"name": "gitlab", "upstream": "http://192.168.1.20:80"}]}

    def generation(self, cert=1, key=1, **kwargs):
        return candidate(
            self.options, (self.base / f"certificate{cert}.pem").read_bytes(),
            (self.base / f"key{key}.pem").read_bytes(), self.runtime, **kwargs,
        )

    def test_domain_is_discovered_from_wildcard_without_dns_token(self):
        directory = self.generation(ca_file=self.ca_file)
        self.assertEqual((directory / "domain").read_text(), "test-home.duckdns.org")
        config = (directory / "Caddyfile").read_text()
        self.assertIn("gitlab.test-home.duckdns.org", config)
        self.assertIn('reverse_proxy "http://192.168.1.20:80"', config)
        self.assertNotIn("dns duckdns", config)
        self.assertNotIn("tls internal", config)

    def test_mismatched_renewal_keeps_previous_files_and_cleans_candidate(self):
        active = self.generation(ca_file=self.ca_file)
        previous = {p.name: p.read_bytes() for p in active.iterdir()}
        with self.assertRaises(ssl.SSLError):
            self.generation(cert=2, key=1, ca_file=self.ca_file)
        self.assertEqual(list(self.runtime.iterdir()), [active])
        self.assertEqual(previous, {p.name: p.read_bytes() for p in active.iterdir()})

    def test_valid_renewal_uses_new_matching_key_without_modifying_active_generation(self):
        active = self.generation(ca_file=self.ca_file)
        renewed = self.generation(cert=2, key=2, ca_file=self.ca_file)
        self.assertNotEqual(active, renewed)
        self.assertNotEqual((active / "privkey.pem").read_bytes(), (renewed / "privkey.pem").read_bytes())
        self.assertIn(str(renewed / "fullchain.pem"), (renewed / "Caddyfile").read_text())
        self.assertTrue((active / "Caddyfile").exists())

    def test_untrusted_private_ca_is_rejected_by_default(self):
        with self.assertRaisesRegex(ValueError, "trusted by the system"):
            self.generation()
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_wrong_domain_is_rejected(self):
        self.options["domain"] = "someone-else.duckdns.org"
        with self.assertRaisesRegex(ValueError, "covered"):
            self.generation(ca_file=self.ca_file)

    def test_non_wildcard_certificate_requires_duckdns_change(self):
        with self.assertRaisesRegex(ValueError, "wildcard"):
            domain_and_routes({}, {"test-home.duckdns.org"})

    def test_route_names_cannot_escape_wildcard_or_inject_configuration(self):
        for name in ("nested.name", "*.all", "bad/name", "name\nrespond", "Name"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "DNS labels"):
                domain_and_routes({"routes": [{"name": name, "upstream": "http://host:80"}]},
                                  {"*.test-home.duckdns.org"})

    def test_duplicate_routes_are_rejected(self):
        self.options["routes"] *= 2
        with self.assertRaisesRegex(ValueError, "unique"):
            self.generation(ca_file=self.ca_file)

    def test_upstreams_require_safe_http_addresses_and_keep_https_validation(self):
        for value in ("http://host:80", "https://192.168.1.20:443", "http://[::1]:8080"):
            self.assertEqual(upstream_url(value), value)
        for value in ("http://user:secret@host", "file:///etc/passwd", "http://host/path",
                      "http://host?query", "http://host:0", 'http://host\nrespond "oops"', "http://{host}"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                upstream_url(value)

    def test_certificate_paths_cannot_read_outside_ssl(self):
        ssl_directory = self.runtime / "ssl"
        ssl_directory.mkdir()
        outside = self.runtime / "outside.pem"
        outside.write_text("not a certificate")
        (ssl_directory / "escape.pem").symlink_to(outside)
        for name in ("../outside.pem", "/outside.pem", "escape.pem"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                source_file(ssl_directory, name)

    def test_invalid_caddy_generation_is_not_reloaded(self):
        directory = self.generation(ca_file=self.ca_file)
        with patch("lan_https.runtime.caddy", side_effect=ValueError("invalid config")) as command:
            with self.assertRaisesRegex(ValueError, "invalid config"):
                apply_generation(directory, running=True)
        self.assertEqual(command.call_count, 1)
        self.assertEqual(command.call_args.args[0], "validate")


if __name__ == "__main__":
    unittest.main()
