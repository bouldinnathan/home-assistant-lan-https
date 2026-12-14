# 0.1.1

- Keep Start on boot off by default so DuckDNS and proxy routes can be configured first.
- Allow the DuckDNS domain field to be omitted so the wildcard certificate can supply it.

# 0.1.0

- Initial experimental LAN proxy using the existing DuckDNS app's certificates.
- Detect the domain from its wildcard certificate; configure one name and upstream per service.
- Validate certificate/key pairs and reload complete renewals automatically.

