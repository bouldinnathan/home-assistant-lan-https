# LAN Certificate Authority

Experimental Home Assistant OS app packaging Smallstep step-ca 0.30.2.

- HTTPS/ACME API on TCP port 9000.
- Intermediate key, CA configuration, and database in `/data/step`.
- Root key prepared and retained offline.
- One-time import; existing CA state is never replaced automatically.
- Cold backups to stop the database before copying it.

Clients must trust this CA's public root certificate. For HTTPS with no client certificate installation, use the public-domain architecture described in the [project README](../README.md).

See [DOCS.md](DOCS.md) for setup and recovery.

