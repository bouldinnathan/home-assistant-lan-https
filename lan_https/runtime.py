"""Use DuckDNS app certificates, retaining the active config if a renewal is incomplete."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit


RUNTIME = Path("/tmp/lan-https")
ADMIN = f"unix/{RUNTIME}/admin.sock"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN = re.compile(rf"{LABEL}\.duckdns\.org")


def source_file(directory, name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name):
        raise ValueError("Certificate and key names must be filenames inside /ssl")
    path = (directory / name).resolve(strict=True)
    if directory.resolve() not in path.parents or not path.is_file():
        raise ValueError("Certificate and key must remain inside /ssl")
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Certificate or key file exceeds 1 MiB")
    return path.read_bytes()


def upstream_url(value):
    if not isinstance(value, str) or any(c.isspace() for c in value) or any(c in value for c in '{}"\\'):
        raise ValueError("An upstream must be an http:// or https:// address and optional port")
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("Upstreams cannot contain credentials, paths, queries, or fragments")
    if not re.fullmatch(r"[a-zA-Z0-9.:-]+", parsed.hostname):
        raise ValueError("Use an IP address or DNS hostname for each upstream")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("The upstream port must be between 1 and 65535")
    return value.rstrip("/")


def domain_and_routes(options, dns_names):
    domain = options.get("domain", "")
    if not domain:
        candidates = {name[2:] for name in dns_names if name.startswith("*.") and DOMAIN.fullmatch(name[2:])}
        if len(candidates) != 1:
            raise ValueError("Expected one DuckDNS wildcard certificate. Enable it in the existing DuckDNS app first")
        domain = candidates.pop()
    if not isinstance(domain, str) or not DOMAIN.fullmatch(domain) or f"*.{domain}" not in dns_names:
        raise ValueError("The domain must be a DuckDNS name covered by the wildcard certificate")
    routes = []
    names = set()
    configured = options.get("routes", [])
    if not isinstance(configured, list):
        raise ValueError("routes must be a list of service names and upstream addresses")
    for route in configured:
        if not isinstance(route, dict) or not isinstance(route.get("name"), str):
            raise ValueError("Each route needs a name and upstream")
        name = route["name"]
        if not re.fullmatch(LABEL, name) or name in names:
            raise ValueError("Service names must be unique lowercase DNS labels, such as gitlab")
        names.add(name)
        routes.append((f"{name}.{domain}", upstream_url(route.get("upstream"))))
    return domain, routes


def check_certificate(directory, *, ca_file=None):
    certificate = directory / "fullchain.pem"
    key = directory / "privkey.pem"
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)  # Also rejects mismatched keys.
    command = ["openssl", "verify", "-purpose", "sslserver"]
    if ca_file is not None:  # Used only by local tests with a disposable CA.
        command.extend(["-CAfile", str(ca_file)])
    result = subprocess.run(
        [*command, "-untrusted", str(certificate), str(certificate)], capture_output=True,
    )
    if result.returncode:
        raise ValueError("Certificate chain must be current and trusted by the system CA store")
    result = subprocess.run(
        ["openssl", "x509", "-in", str(certificate), "-noout", "-ext", "subjectAltName"],
        capture_output=True, check=True, text=True,
    )
    return set(re.findall(r"DNS:([^,\s]+)", result.stdout))


def caddyfile(domain, routes, directory):
    quote = json.dumps
    lines = [
        "{", f"\tadmin {ADMIN}", "\tauto_https off", "\tpersist_config off", "}", "",
        f"https://*.{domain}:8443 {{",
        f"\ttls {quote(str(directory / 'fullchain.pem'))} {quote(str(directory / 'privkey.pem'))}",
    ]
    for index, (host, _) in enumerate(routes):
        lines.append(f"\t@service_{index} host {host}")
    lines.extend(["\troute {", '\t\trespond /__lan_https_health "ok" 200'])
    for index, (_, upstream) in enumerate(routes):
        lines.extend([
            f"\t\thandle @service_{index} {{", f"\t\t\treverse_proxy {quote(upstream)}", "\t\t}",
        ])
    lines.extend([
        '\t\trespond "Unknown service" 404', "\t}", "}", "",
        f"http://*.{domain}:8080 {{", "\tredir https://{host}{uri} 308", "}", "",
    ])
    return "\n".join(lines)


def candidate(options, certificate, key, runtime=RUNTIME, *, ca_file=None):
    """Prepare a complete, verified generation without touching the active generation."""
    directory = Path(tempfile.mkdtemp(prefix="generation-", dir=runtime))
    try:
        (directory / "fullchain.pem").write_bytes(certificate)
        (directory / "privkey.pem").write_bytes(key)
        (directory / "privkey.pem").chmod(0o600)
        dns_names = check_certificate(directory, ca_file=ca_file)
        domain, routes = domain_and_routes(options, dns_names)
        (directory / "Caddyfile").write_text(caddyfile(domain, routes, directory))
        (directory / "domain").write_text(domain)
        return directory
    except Exception:
        shutil.rmtree(directory)
        raise


def caddy(*arguments):
    result = subprocess.run(["caddy", *map(str, arguments)], capture_output=True, timeout=20)
    if result.returncode:
        # Avoid logging certificates, credentials in URLs, or private configuration.
        raise ValueError("Caddy rejected the proposed configuration; the active generation was retained")


def apply_generation(directory, *, running):
    config = directory / "Caddyfile"
    caddy("validate", "--config", config, "--adapter", "caddyfile")
    if running:
        caddy("reload", "--config", config, "--adapter", "caddyfile", "--address", ADMIN, "--force")


def healthcheck():
    domain = (RUNTIME / "domain").read_text().strip()
    context = ssl.create_default_context()
    with socket.create_connection(("127.0.0.1", 8443), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname=f"healthcheck.{domain}") as connection:
            connection.sendall(
                f"GET /__lan_https_health HTTP/1.1\r\nHost: healthcheck.{domain}\r\nConnection: close\r\n\r\n".encode()
            )
            if not connection.recv(1024).startswith(b"HTTP/1.1 200"):
                raise ValueError("HTTPS health check failed")


def main():
    os.umask(0o077)
    if sys.argv[1:] == ["--healthcheck"]:
        healthcheck()
        return
    if sys.argv[1:]:
        raise ValueError("Unexpected startup arguments")
    os.environ.pop("SUPERVISOR_TOKEN", None)
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    process = None
    active = None
    identity = None
    last_error = None
    try:
        while not stop.is_set():
            if process is not None and process.poll() is not None:
                raise RuntimeError(f"Caddy exited with status {process.returncode}")
            pending = None
            try:
                options = json.loads(Path("/data/options.json").read_text())
                certificate = source_file(Path("/ssl"), options.get("certfile", "fullchain.pem"))
                key = source_file(Path("/ssl"), options.get("keyfile", "privkey.pem"))
                current = hashlib.sha256(json.dumps(options, sort_keys=True).encode() + certificate + key).digest()
                if current != identity:
                    pending = candidate(options, certificate, key)
                    apply_generation(pending, running=process is not None)
                    if process is None:
                        process = subprocess.Popen([
                            "caddy", "run", "--config", str(pending / "Caddyfile"), "--adapter", "caddyfile",
                        ])
                    domain = (pending / "domain").read_text()
                    (RUNTIME / "domain").write_text(domain)
                    previous, active, pending = active, pending, None
                    if previous:
                        shutil.rmtree(previous)
                    identity = current
                    print(f"LAN HTTPS active for configured services under {domain}", flush=True)
                last_error = None
            except (OSError, ValueError, ssl.SSLError, subprocess.SubprocessError) as error:
                message = str(error)
                if message != last_error:
                    print(f"Waiting for valid DuckDNS certificates/configuration: {message}", file=sys.stderr, flush=True)
                    last_error = message
            finally:
                if pending:
                    shutil.rmtree(pending)
            stop.wait(30)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, ssl.SSLError) as error:
        print(f"LAN HTTPS failed: {error}", file=sys.stderr)
        sys.exit(1)
