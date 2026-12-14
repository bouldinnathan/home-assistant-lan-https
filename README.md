# LAN HTTPS for Home Assistant

**LAN HTTPS** gives LAN services such as GitLab browser-trusted HTTPS. It uses the wildcard certificate renewed by the Home Assistant DuckDNS app and automatically reloads valid renewals. Clients use their existing public trust stores.

## Install from GitHub

Requires **Home Assistant OS** on `amd64` or `aarch64`. The Supervisor builds the apps from their Dockerfiles when you install them.

[![Add the LAN HTTPS repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbouldinnathan%2Fhome-assistant-lan-https)

1. Use the button above to add the repository. You can also enter `https://github.com/bouldinnathan/home-assistant-lan-https` under **Settings → Apps → Install app → ⋮ → Repositories**. On older releases, look for **Add-ons → Add-on Store**.
2. Open [LAN HTTPS in Home Assistant](https://my.home-assistant.io/redirect/supervisor_app/?app=507e8360_lan_https) and select **Install**. You can also select **LAN HTTPS** in the **LAN HTTPS for Home Assistant** section of the store.
3. Configure DuckDNS and your first proxy route before starting the app. [LAN HTTPS setup guide](lan_https/DOCS.md).

If the app is missing, check for updates from the app store menu and refresh the page. Older releases may require **Advanced Mode** in your user profile to show experimental apps.

## Install locally

1. Extract the [LAN HTTPS archive](dist/lan_https-0.1.0.tar.gz) or use the [`lan_https/`](lan_https/) source folder. Copy the entire folder into `local_apps/` through your file access app. Older file access apps may expose that directory as `/addons`. Keep `config.yaml` and `Dockerfile` in `local_apps/lan_https/`.
2. Open **Settings → Apps → Install app**, use **⋮ → Check for updates**, and install **LAN HTTPS** under **Local apps**.
3. Follow the [DuckDNS, proxy, and LAN DNS setup](lan_https/DOCS.md). See [Home Assistant's local app guide](https://contributors.home-assistant.io/apps/first-app/).

If you switch from a local install to a GitHub install, save your LAN HTTPS options and copy them to the new app. Stop the local app before starting the GitHub copy so the new app can bind to ports 80 and 443. Home Assistant assigns each repository its own app ID. [Home Assistant's repository ID documentation](https://contributors.home-assistant.io/apps/guides/repository/#the-repository-id).

## LAN Certificate Authority

The optional [LAN Certificate Authority](step_ca/README.md) app packages Smallstep step-ca for networks where you can distribute a private root certificate to every client. Add the repository above, then [open LAN Certificate Authority in Home Assistant](https://my.home-assistant.io/redirect/supervisor_app/?app=507e8360_step_ca) and select **Install**. Prepare and import the CA before starting the app. [Private CA setup guide](step_ca/DOCS.md).

## Tests

Run the local tests from the repository root using Python 3 and OpenSSL.

```sh
python3 -m unittest discover -s tests -v
```

The tests cover proxy domain discovery, certificate trust, matched and mismatched renewals, upstream validation, and private CA import and persistence.
