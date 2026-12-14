#!/usr/bin/env python3
"""Create CA material offline; only the import directory goes to Home Assistant."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile


def dns_name(value, *, wildcard=False):
    name = value[2:] if wildcard and value.startswith("*.") else value
    labels = name.split(".")
    if len(name) > 253 or len(labels) < 2 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in labels
    ):
        raise ValueError(f"Use a lowercase fully qualified DNS name: {value}")
    return value


def configuration(ca_dns, allowed_dns):
    return {
        "root": "/data/step/certs/root_ca.crt",
        "crt": "/data/step/certs/intermediate_ca.crt",
        "key": "/data/step/secrets/intermediate_ca_key",
        "address": ":9000",
        "dnsNames": [ca_dns, "localhost", "127.0.0.1"],
        "logger": {"format": "json"},
        "db": {"type": "badgerv2", "dataSource": "/data/step/db"},
        "authority": {
            "claims": {
                "minTLSCertDuration": "5m",
                "maxTLSCertDuration": "168h",
                "defaultTLSCertDuration": "168h",
                "disableRenewal": False,
                "allowRenewalAfterExpiry": False,
            },
            "policy": {"x509": {
                "allow": {"dns": allowed_dns},
                "allowWildcardNames": False,
            }},
            "provisioners": [{"type": "ACME", "name": "lan"}],
        },
    }


def run(*arguments):
    subprocess.run(["openssl", *map(str, arguments)], check=True, stdout=subprocess.DEVNULL)


def initialize(output, root_password_file, ca_dns="ca.home.arpa", allowed_dns=None):
    ca_dns = dns_name(ca_dns)
    allowed_dns = [dns_name(name, wildcard=True) for name in (allowed_dns or ["*.home.arpa"])]
    output = Path(output).absolute()
    root_password_file = Path(root_password_file).resolve(strict=True)
    password_lines = root_password_file.read_bytes().splitlines()
    if not password_lines or not password_lines[0].strip():
        raise ValueError("The root password file must contain a nonempty first line")
    if output.exists():
        raise ValueError("Output already exists; choose a new directory to avoid replacing a CA")
    if output in root_password_file.parents:
        raise ValueError("Keep the root password outside the output directory")
    if not shutil.which("openssl"):
        raise ValueError("OpenSSL is required")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Generate under the destination filesystem; expose the final bundle only when complete.
    staging = Path(tempfile.mkdtemp(prefix=".lan-ca-", dir=output.parent))
    try:
        offline = staging / "offline"
        bundle = staging / "import"
        for relative in ("certs", "config", "secrets"):
            (bundle / relative).mkdir(parents=True, mode=0o700)
        offline.mkdir(mode=0o700)
        root_key = offline / "root_ca_key"
        root_cert = offline / "root_ca.crt"
        intermediate_key = bundle / "secrets/intermediate_ca_key"
        intermediate_cert = bundle / "certs/intermediate_ca.crt"
        intermediate_password = bundle / "secrets/password"
        intermediate_password.write_text(secrets.token_urlsafe(48) + "\n")
        intermediate_password.chmod(0o600)
        run("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-aes-256-cbc", "-pass", f"file:{root_password_file}", "-out", root_key)
        run("req", "-new", "-x509", "-sha256", "-key", root_key,
            "-passin", f"file:{root_password_file}", "-out", root_cert,
            "-days", "3650", "-subj", "/CN=LAN Root CA",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:1",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash")
        run("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-aes-256-cbc", "-pass", f"file:{intermediate_password}", "-out", intermediate_key)
        csr = staging / "intermediate.csr"
        extensions = staging / "intermediate.ext"
        run("req", "-new", "-sha256", "-key", intermediate_key,
            "-passin", f"file:{intermediate_password}", "-out", csr,
            "-subj", "/CN=LAN Intermediate CA")
        extensions.write_text(
            "basicConstraints=critical,CA:TRUE,pathlen:0\n"
            "keyUsage=critical,keyCertSign,cRLSign\n"
            "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
        )
        run("x509", "-req", "-sha256", "-in", csr, "-CA", root_cert,
            "-CAkey", root_key, "-passin", f"file:{root_password_file}",
            "-set_serial", f"0x{secrets.token_hex(16)}", "-days", "1825",
            "-extfile", extensions, "-out", intermediate_cert)
        csr.unlink()
        extensions.unlink()
        shutil.copyfile(root_cert, bundle / "certs/root_ca.crt")
        (bundle / "config/ca.json").write_text(json.dumps(configuration(ca_dns, allowed_dns), indent=2) + "\n")
        der = subprocess.check_output(["openssl", "x509", "-in", str(root_cert), "-outform", "DER"])
        fingerprint = hashlib.sha256(der).hexdigest()
        (offline / "root-fingerprint.txt").write_text(fingerprint + "\n")
        for path in [staging, *staging.rglob("*")]:
            path.chmod(0o700 if path.is_dir() else 0o600)
        staging.rename(output)
        return fingerprint
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory on offline/encrypted storage")
    parser.add_argument("--root-password-file", type=Path, required=True, help="Password file kept offline")
    parser.add_argument("--ca-dns", default="ca.home.arpa")
    parser.add_argument("--allow-dns", action="append", help="Repeatable name or first-label wildcard; default: *.home.arpa")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        fingerprint = initialize(args.output, args.root_password_file, args.ca_dns, args.allow_dns)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"CA initialization failed: {error}\n")
    print(f"CA prepared at {args.output}")
    print("Copy only the import directory to Home Assistant. Keep offline/ and the root password offline.")
    print(f"Root SHA-256 fingerprint: {fingerprint}")
    print(f"ACME directory: https://{args.ca_dns}:9000/acme/lan/directory")


if __name__ == "__main__":
    main()
