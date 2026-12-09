'''Structured views of the API responses whose full shape was actually
confirmed against a live capture (see account.py/essential.py module
docstrings for which endpoints that covers). Endpoints whose response
body wasn't captured are returned as raw dicts instead of being forced
into a dataclass here - see get_devices()/get_clients()/
get_dashboard_overview() in essential.py.
'''
from __future__ import annotations

import dataclasses
import datetime


@dataclasses.dataclass
class Organization:
    '''One entry from Cloud Manager's organization-list.'''
    org_id: str
    name: str
    category: str
    site_num: int
    role: int
    msp_mode: bool
    central_enable: bool
    network_enable: bool
    surveillance_enable: bool


@dataclasses.dataclass
class OrganizationHosts:
    '''Per-organization regional API base URLs (account/{org}/hosts) -
    each product an organization can have enabled gets its own base
    URL, which can differ in region from the account's own Cloud
    Manager host. Any product not enabled for this organization is
    None rather than an empty string.
    '''
    omada: str | None
    essential: str | None
    central: str | None
    vms: str | None
    redirect_url: str | None


@dataclasses.dataclass
class OnPremiseControllerSummary:
    '''One entry from Cloud Access's cloudaccess/organizations list -
    an on-premise hardware controller (e.g. an OC200) this account can
    reach remotely through TP-Link's cloud proxy. Pass `device_id` to
    OmadaCloudAccount.onpremise_controller() to connect to one.
    '''
    device_id: str
    alias: str
    status: int
    device_mac: str
    device_model: str
    device_hw_ver: str
    show_model: str
    controller_version: str
    fw_ver: str
    ip: str
    sites: int
    devices: int
    clients: int
    alerts: int
    category: str
    sn: str
    app_server_url: str
    connector_url: str
    omadac_id: str
    mfa_status: bool


@dataclasses.dataclass
class Site:
    '''One entry from the Essential Controller's user/sites.'''
    site_id: str
    name: str
    favorite: bool


@dataclasses.dataclass
class SitePrivilege:
    '''The current user's site access (current/user-detail's
    sitePrivilege block) - `all_sites=True` means every site in the
    organization, regardless of what's listed in site_ids.
    '''
    all_sites: bool
    service_type: int
    site_ids: list[str]


@dataclasses.dataclass
class CurrentUser:
    '''The logged-in user, from the Essential Controller's
    current/user-detail.'''
    user_id: str
    email: str
    name: str
    role_id: str
    role_name: str
    user_level: int
    site_privilege: SitePrivilege


@dataclasses.dataclass
class SpeedTestPort:
    '''One WAN port a gateway speed test can run on (dashboard/gateway/
    isp/load's ispArr). Pass `port_uuid` to start_speed_test().'''
    port_uuid: str
    port: int | None
    name: str
    online: bool
    ip: str
    max_bandwidth_mbps: int | None


@dataclasses.dataclass
class SpeedTestGateway:
    '''A site's gateway as the speed test sees it.'''
    mac: str
    name: str
    supports_speed_test: bool
    ports: list[SpeedTestPort]


@dataclasses.dataclass
class SpeedTestResult:
    '''One WAN port's speed test result - from a run in progress
    (get_speed_test_progress()) or a finished one
    (get_speed_test_history(), where port_name is blank: the controller
    doesn't send it there).'''
    port: int | None
    port_name: str
    status: int                 # 2 running, 1 finished (see _speed_test.py)
    progress: float             # 1.0 once download is measured, 2.0 once upload is
    download_bps: int
    upload_bps: int
    latency_ms: int | None
    isp: str
    server_name: str
    server_location: str
    tested_at: datetime.datetime | None

    @property
    def running(self) -> bool:
        return self.status == 2

    @property
    def download_mbps(self) -> float:
        return round(self.download_bps / 1_000_000, 1)

    @property
    def upload_mbps(self) -> float:
        return round(self.upload_bps / 1_000_000, 1)


@dataclasses.dataclass
class SpeedTestProgress:
    '''A gateway's current or just-finished speed test.'''
    status: int                 # 0 nothing to report, 2 running, 1 finished
    results: list[SpeedTestResult]

    @property
    def running(self) -> bool:
        return self.status == 2


@dataclasses.dataclass
class FirmwareStatus:
    '''A device's firmware, from a get_devices() entry (see firmware.py).
    `upgrade_available` is None when the device isn't connected: the
    controller doesn't report it then.'''
    mac: str
    name: str
    model: str
    device_type: str            # "gateway" / "switch" / "ap"
    status_label: str
    firmware_version: str       # long form, e.g. "1.0.7 Build 20260718 Rel.11174"
    current_version: str        # short form, e.g. "1.0.7"
    latest_version: str | None
    upgrade_available: bool | None
    downloading: bool
