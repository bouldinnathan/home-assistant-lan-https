# LAN HTTPS

Home Assistant OS reverse proxy using certificates renewed by the existing DuckDNS app. Access configured services at `https://SERVICE.YOURHOME.duckdns.org` using the normal trust store on current browsers and devices.

The app automatically discovers the DuckDNS domain from its wildcard certificate and reloads renewed certificates. Configure only a service name and its upstream address for each route. It has no management website and does not need the DuckDNS token.

See [installation](../README.md) and the [DuckDNS, proxy, and LAN DNS setup](DOCS.md). This app is experimental.
