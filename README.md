# Omada Automations
[![Tests](https://github.com/dmcken/omada_automata/actions/workflows/tests.yml/badge.svg)](https://github.com/dmcken/omada_automata/actions/workflows/tests.yml)
[![Ruff](https://github.com/dmcken/omada_automata/actions/workflows/ruff.yml/badge.svg)](https://github.com/dmcken/omada_automata/actions/workflows/ruff.yml)

Automate login to TP-Link's Omada Cloud (id.tplinkcloud.com /
omada-cloud web UI) and fetch data from both an "Omada Essential"
cloud-hosted controller and an on-premise hardware controller (e.g. an
OC200) reached remotely through Cloud Access - sites, devices,
clients, alerts, network-check tools (ping/traceroute/dns-lookup/
arp-table), gateway speed tests and firmware upgrade detection for both.

## Modules

- `OmadaCloudAccount` - unified-ID SSO login (email/password, with
  TOTP 2FA support via `verify_mfa()`), plus Cloud Manager
  account/organization data (organization list, per-organization API
  hosts) and Cloud Access on-premise controller discovery
  (`list_onpremise_controllers()`). Also covers logout, and session
  caching (`get_session_state()`/`restore_session_state()`/
  `is_logged_in()`) so a repeatedly-invoked caller (a monitoring job
  run on a schedule) can skip the full login chain on every run.
- `EssentialController` - one organization's cloud-hosted Essential
  Controller - sites, devices, clients, alert counts, dashboard
  overview, network-check tools, gateway speed tests. Obtained via
  `OmadaCloudAccount.essential_controller(org_id)`.
- `OnPremiseController` - one on-premise hardware controller (e.g. an
  OC200), reached through TP-Link's Cloud Access proxy rather than
  directly - sites, devices, clients, alert count, network-check
  tools, gateway speed tests (same paths as Essential, not yet
  confirmed live on-premise). Confirmed live to run the *same* underlying controller
  software as Essential Controller, just through a different base URL.
  Obtained via `OmadaCloudAccount.onpremise_controller(device_id)`.
- `firmware_status()` / `upgrades_available()` - firmware upgrade
  detection from the `get_devices()` entries either controller
  returns (no extra API calls). An offline device's upgrade state is
  reported as unknown (`None`): the controller doesn't flag it then.

Verified live against a real "Omada Essential" free-tier account (two
organizations - one cloud-hosted with two sites, one on-premise OC200
with one site). See the module docstrings in
[src/omada_automata/account.py](src/omada_automata/account.py),
[src/omada_automata/essential.py](src/omada_automata/essential.py), and
[src/omada_automata/onpremise.py](src/omada_automata/onpremise.py) for
exactly what's confirmed vs assumed - in particular, `get_devices()`
and `get_clients()` on both controller classes return raw dicts/lists
rather than parsed dataclasses. Their shapes have now been confirmed
against a live account, just not yet turned into dataclasses.

Not covered yet: Omada Central (a separate dashboard product also seen
in the source capture), and state-changing operations other than
starting a gateway speed test (e.g. starting a firmware upgrade).

## Install

See [INSTALL](INSTALL.md)

## Running tests

Tests are pure unit tests (no live account touched) - HTTP calls are
mocked with `requests-mock`, and response parsing is exercised against
fixtures under `tests/fixtures/` shaped to match a real captured
session, with account-identifying values replaced by placeholders.

```sh
uv sync --group dev  # or: pip install -e .[test]
uv run pytest        # or: pytest
```

## Examples

Minimal usage:
```python
import omada_automata

account = omada_automata.OmadaCloudAccount()
account.login('you@example.com', 'your-password')

orgs = account.list_organizations()
controller = account.essential_controller(orgs[0].org_id)

for site in controller.get_sites():
    print(site.name, controller.get_alert_count(site.site_id))
    devices = controller.get_devices(site.site_id)  # raw dict, shape unconfirmed
```

Gateway speed tests (Omada Network 6.2+; a test saturates the WAN
link for ~40 s, so calls in progress at the site will suffer):
```python
gateway = controller.get_speed_test_gateways(site_id)[0]
print(gateway.supports_speed_test, [(p.name, p.online) for p in gateway.ports])

# Blocking: start on every online WAN port and wait for the result.
for result in controller.run_speed_test(site_id, gateway.mac):
    print(result.port_name, result.download_mbps, result.upload_mbps, result.latency_ms)

# Or step by step: start_speed_test(), then poll get_speed_test_progress().
controller.start_speed_test(site_id, gateway.mac, [gateway.ports[0].port_uuid])
progress = controller.get_speed_test_progress(site_id, gateway.mac)

# Past results for one WAN port, newest first.
history = controller.get_speed_test_history(site_id, gateway.mac, gateway.ports[0].port_uuid)
```

Firmware upgrades available:
```python
devices = controller.get_devices(site_id)['data']
for status in omada_automata.upgrades_available(devices):
    print(status.name, status.model, status.current_version, '->', status.latest_version)
```

On-premise controllers (e.g. an OC200) work the same way, just
discovered/connected differently - no `site_id` needed for alerts or
devices (not site-scoped there), and no `dashboard overview`:
```python
for summary in account.list_onpremise_controllers():
    controller = account.onpremise_controller(summary.device_id)
    print(summary.alias, controller.get_alert_count())
    devices = controller.get_devices()  # raw dict, shape unconfirmed

    for site in controller.get_sites():
        clients = controller.get_clients(site.site_id)  # raw dict, shape unconfirmed
        result = controller.ping(site.site_id, ['AA-BB-CC-DD-EE-FF'], dest='8.8.8.8')
```

Caching a session across repeated runs (e.g. a monitoring job invoked
by cron, where logging in from scratch every time would be wasteful):
```python
account = omada_automata.OmadaCloudAccount()

cached_state = load_from_wherever_you_store_it()  # your own storage, not this package's concern
if cached_state:
    account.restore_session_state(cached_state)

if not account.is_logged_in():
    account.login('you@example.com', 'your-password')
    save_to_wherever_you_store_it(account.get_session_state())

# ... use account/controller as normal ...

account.logout()  # only when you actually want to end the session
```

[examples/walkthrough.py](examples/walkthrough.py) exercises every
fetch method currently in the package - login (with the session-cache
pattern above, cached to `examples/.omada_session.json`),
account/organization data, then sites/devices/clients/alerts/dashboard
for each site - against a real account, reading credentials from
`examples/.env` rather than hardcoding them:

```sh
cp examples/.env.example examples/.env   # then fill in OMADA_EMAIL/OMADA_PASSWORD
uv sync --group examples
uv run python examples/walkthrough.py           # logs in, or reuses the cached session
uv run python examples/walkthrough.py --logout  # logs out and removes the cache
```

`examples/.env` is gitignored (matches the repo-wide `.env` rule) -
never commit real credentials. `OMADA_ORG_ID`/`OMADA_SITE_ID` in that
file are optional - leave them blank to use the first organization/all
sites the account has access to. `examples/.omada_session.json` is
also gitignored - it holds a live session cookie/CSRF token, which is
as sensitive as a password.
