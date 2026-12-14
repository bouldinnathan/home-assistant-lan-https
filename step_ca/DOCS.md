# Private CA setup

This experimental app requires Home Assistant OS. It provides certificate issuance, not automatic trust installation on clients. For browser trust without client setup, use a publicly trusted domain certificate instead.

## Prepare the CA offline

Download and extract the [repository source](https://github.com/bouldinnathan/home-assistant-lan-https/archive/refs/heads/main.zip) to get `tools/initialize_ca.py`. On a separate Linux or macOS machine with Python 3 and OpenSSL 1.1.1 or later, disconnect networking and run the commands below from the source directory. Replace `/path/to/offline` with your encrypted storage location.

```sh
umask 077
openssl rand -base64 48 > /path/to/offline/root-password
python3 tools/initialize_ca.py \
  --output /path/to/offline/lan-ca \
  --root-password-file /path/to/offline/root-password \
  --ca-dns ca.home.arpa \
  --allow-dns '*.home.arpa'
```

Record the printed root SHA-256 fingerprint. Retain `lan-ca/offline/` and `root-password` offline; both are needed for future intermediate rotation. The root lasts ten years and the intermediate five years. Plan rotation before expiry. The intermediate has a separate, randomly generated password.

The default issuance policy allows a single label under `home.arpa` and disallows wildcard certificates. To restrict issuance to GitLab, use `--allow-dns gitlab.home.arpa`. Repeat that argument for additional names. Defaults are seven-day leaf certificates with renewal after expiry disabled. The policy is generated into `import/config/ca.json`; choose the names before importing. [Smallstep documents these policy semantics](https://smallstep.com/docs/step-ca/policies/).

## Install and import

1. Add this repository in Home Assistant using the [GitHub installation instructions](../README.md), then select **LAN Certificate Authority** and install it. For a local install, follow the same README's local instructions using the `step_ca/` source folder. Wait to start the app until the prepared CA is in place.
2. In your file access app, find the installed app's folder under `/app_configs/`. It is named `<repository-id>_step_ca` after a repository install or `local_step_ca` after a local install. Older file access apps may expose `/app_configs` as `/addon_configs`. [Home Assistant's repository ID documentation](https://contributors.home-assistant.io/apps/guides/repository/#the-repository-id).
3. Create `import/` inside that folder and copy **only the contents of the generated `lan-ca/import/` directory** to it, preserving the subfolders. Keep `offline/` and the root password on the offline machine. Protect the transfer because it carries the intermediate key and its password.
4. Start the app. It validates the certificates and encrypted key, imports them into `/data/step`, and starts step-ca as its unprivileged `step` user. Startup requires a valid import or existing CA data.
5. After verifying the service, remove the transfer folder from the app's configuration folder and enable **Start on boot** and **Watchdog**.

The startup script ignores a leftover transfer folder once persistent CA state exists. Reinstalling or deleting the app can remove its private data; retain a tested backup. The public root certificate can be copied from the original offline preparation bundle for client distribution.

## DNS, access, and trust

Configure LAN DNS so `ca.home.arpa` resolves to Home Assistant's LAN IP. Permit LAN clients to reach TCP 9000. For HTTP-01 challenges, the app must resolve each service name, such as `gitlab.home.arpa`, and reach that service on TCP 80. Check IPv4 and IPv6 records and container/VLAN routing.

The ACME directory is:

```text
https://ca.home.arpa:9000/acme/lan/directory
```

The ACME provisioner validates name control; it has no separate per-user registration approval. Limit network access and issuance names accordingly. [Smallstep's provisioner guide](https://smallstep.com/docs/step-ca/provisioners/) describes ACME configuration.

On each client, verify the public root's fingerprint against the offline record before installing it into the applicable OS/application trust store. Install **the public root certificate only**. Client applications with separate trust stores may need their own configuration. This step can be distributed using existing device management, but the app cannot perform it on arbitrary LAN devices.

Test from a workstation with a copy of the public root:

```sh
openssl x509 -in root_ca.crt -outform DER | openssl dgst -sha256
curl --cacert root_ca.crt https://ca.home.arpa:9000/health
curl --cacert root_ca.crt https://ca.home.arpa:9000/acme/lan/directory
```

Health should report `{"status":"ok"}`. Configure an ACME client on the service or its reverse proxy to use that directory and root. The service retains its own private key. Schedule renewals well before the seven-day expiry; reloading the service after renewal is part of that client's setup. [Smallstep's ACME client examples](https://smallstep.com/docs/tutorials/acme-protocol-acme-clients/) cover client trust and renewal.

## Back up and restore

The app specifies `backup: cold`, so Supervisor stops it during backup. Its private `/data` storage includes the intermediate key, its decryption password, configuration, and database. Protect backups as signing credentials. See [Home Assistant's backup options](https://contributors.home-assistant.io/apps/reference/configuration/#backups) and [persistent storage](https://contributors.home-assistant.io/apps/reference/environment/#folders).

Test a restore before relying on this CA:

1. Issue a test certificate, record the root fingerprint and certificate chain, and create a backup including this app.
2. Stop the original CA. Restore the backup to an isolated Home Assistant test instance with the same app identity. Avoid simultaneous writable copies of this CA database.
3. Start the restored app without an import folder. Confirm that the public root fingerprint matches, the previous ACME account can request a new certificate, and the test certificate can renew using the intended client.
4. Verify that the service reloads the renewed certificate and that existing clients still trust it. Return to the chosen production instance.

A fresh import alone is not a database restore: it does not recover ACME accounts or issuance history. Preserve the full private `/data/step` state through Supervisor backups. During Home Assistant downtime, certificates already issued remain usable until they expire, while issuance and renewal pause.

## Validation status

Local tests verify certificate and key generation and import handling. The image builds on `amd64` and `aarch64`. A local `amd64` startup test verifies first import, the HTTPS health check, and the ACME directory. Live ACME issuance and renewal and Home Assistant backup restoration still require deployment testing.
