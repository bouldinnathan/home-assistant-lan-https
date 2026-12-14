# LAN HTTPS with the existing DuckDNS app

Install **LAN HTTPS** using the [repository or local installation instructions](../README.md). Have your Home Assistant LAN IP, DuckDNS hostname, and the LAN addresses of the services you want to proxy ready.

## One-time setup

1. Install the official **DuckDNS** app if needed. In its configuration, set `lets_encrypt.accept_terms` to `true` after accepting the agreement. Under `domains`, use `*.YOURHOME.duckdns.org > YOURHOME.duckdns.org` for the wildcard. Keep your token in DuckDNS and confirm its log shows successful issuance. If Home Assistant already uses that certificate, verify the new certificate still covers its existing hostname. [Official DuckDNS documentation](https://github.com/home-assistant/apps/blob/master/duckdns/DOCS.md).
2. Ensure the Home Assistant host has LAN TCP ports 80 and 443 available. The app maps its internal ports 8080 and 8443 to host ports 80 and 443. If an existing proxy owns those ports, use it for these hostnames or free the ports before starting LAN HTTPS.
3. In **LAN HTTPS → Configuration**, add each service's name and upstream address. Leave `domain` empty to discover it from the certificate. The defaults read `/ssl/fullchain.pem` and `/ssl/privkey.pem`. If DuckDNS writes different filenames, enter them in `certfile` and `keyfile`.
4. In your router's DNS server or LAN resolver, point `*.YOURHOME.duckdns.org` to your Home Assistant LAN IP. Individual DNS entries such as `gitlab.YOURHOME.duckdns.org` also work. Distribute that resolver to clients through DHCP. DNS-01 uses public TXT records, so the service addresses can stay private. [Let's Encrypt DNS-01 documentation](https://letsencrypt.org/docs/challenge-types/#dns-01-challenge).
5. Start LAN HTTPS, check its **Log** tab, and open the service's DuckDNS hostname from a device using the LAN resolver. After a successful test, enable **Start on boot** and **Watchdog**.

Example app options, with a placeholder GitLab backend address that must be replaced:

```yaml
domain: ""
certfile: fullchain.pem
keyfile: privkey.pem
routes:
  - name: gitlab
    upstream: http://GITLAB_LAN_ADDRESS:80
```

If the wildcard certificate is for `*.myhome.duckdns.org`, this publishes `https://gitlab.myhome.duckdns.org`. Each name must be one lowercase DNS label. The certificate covers one level below the DuckDNS hostname, not `service.lan.myhome.duckdns.org`.

## Automatic behavior

- The existing DuckDNS app obtains and renews the certificate and retains its DNS token.
- LAN HTTPS mounts `/ssl` read-only. It does not request Home Assistant or Supervisor API access.
- Every 30 seconds, it checks certificate files and app options for changes. It verifies that the key matches, the certificate chain is currently trusted, and the certificate covers the selected DuckDNS domain.
- It prepares a complete certificate/configuration generation before activation. Invalid or partially written renewals are rejected while the existing generation remains active.
- Caddy reloads valid changes through an internal Unix socket. Its administration endpoint is not exposed to the LAN. [Caddy documents certificate reloads](https://caddyserver.com/docs/command-line#caddy-reload).
- The app does not issue certificates itself and does not create a private CA. Renewals require the existing DuckDNS app's outbound DNS/API and Let's Encrypt access.
- Unknown service names receive 404 responses. WebSocket connections are supported by Caddy's reverse proxy. HTTPS upstreams keep normal certificate verification enabled.

This removes certificate installation from clients using the configured HTTPS URLs. It does not discover or encrypt every LAN protocol, change arbitrary devices, or automatically configure the router. Each application may also need its canonical public URL and trusted proxy setting updated. For GitLab, set the external URL to its new HTTPS hostname and configure proxy termination according to the [GitLab reverse proxy documentation](https://docs.gitlab.com/omnibus/settings/ssl/#configure-a-reverse-proxy-or-load-balancer-ssl-termination). The upstream URL determines whether the proxy-to-service hop uses HTTP or HTTPS.

## Verification and recovery

After the first deployment:

1. Confirm LAN DNS returns your Home Assistant LAN IP for each service name.
2. Visit `https://SERVICE.YOURHOME.duckdns.org/__lan_https_health`; it should return `ok` without a certificate warning. Check the real application URL as well, including login and WebSockets where applicable.
3. Confirm HTTP redirects to the corresponding HTTPS URL and unknown services return 404.
4. After DuckDNS next renews, verify the certificate's new expiry is served within a minute without an app restart.
5. Include both the existing DuckDNS app and LAN HTTPS in Home Assistant backups. Certificate snapshots in this app are temporary; restore the DuckDNS state and `/ssl` certificate files as well as the proxy's options. After a restore, the app waits for a valid certificate before listening.

If deployment fails, stop this app and restore the previous DNS/application proxy settings. No changes to client trust stores need to be undone. Ports, DNS behavior, GitLab settings, and certificate renewal must be verified on the actual LAN before this is considered complete.
