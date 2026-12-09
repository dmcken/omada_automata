'''Shared gateway speed test protocol (Omada Network 6.2+ "Speed Test",
Dashboard > Overview in the web UI). Every call is an openapi/v1 route
under the controller's own prefix ({org_id} on Essential Controller,
{omadac_id} on-premise), authenticated like every other call here
(session cookie + Csrf-Token):

    GET  openapi/v1/{prefix}/sites/{site_id}/dashboard/gateway/isp/load
         -> {"data": [{"mac", "name", "status", "supportSpeedTest",
                       "ispInfo": {"ispArr": [{"portUuid", "port", "name",
                       "onLineStatus", "ip", "maxBandwidth", ...}]}}]}
    POST openapi/v1/{prefix}/sites/{site_id}/gateways/{mac}/speedTest
         {"portUuidList": [portUuid, ...]}  -> {"deviceMac": mac}
    GET  openapi/v1/{prefix}/sites/{site_id}/gateways/{mac}/speedTestResult
         -> {"status", "portSpeedResults": [{"portId", "portName",
             "status", "progress", "down", "up", "latency", "isp",
             "serverName", "serverLocation", "time", ...}]}
    POST openapi/v1/{prefix}/sites/{site_id}/gateways/{mac}/speedTestResult/dateList
         {"portUuid", "currentPage", "currentPageSize"}
         -> {"data": [same shape as portSpeedResults, without portName],
             "totalRows", ...}

Confirmed live on Essential Controller (an ER707-M2 on firmware 1.4.3,
from a HAR of the web UI running a test, then the read-only calls again
through this package's session): every request and response shape above.
`status` (overall and per port) is 0 = nothing running/no result,
2 = running, 1 = finished. `down`/`up` are bit/s, `latency` ms, `time` a
Unix timestamp. `progress` climbed 1.0 (download measured) -> 2.0
(upload measured). The web UI polls speedTestResult about once a second
and a run took ~40 s. Once a finished run has been read, speedTestResult
went back to status 0 with no results a while later - dateList keeps
the history.

On-premise controllers run the same controller software and use the same
openapi/v1 convention for every other route this package calls, so the
same paths are used there - NOT yet confirmed live on-premise.

A speed test saturates the WAN link while it runs: on a live site,
calls/streams in progress will suffer.
'''

from __future__ import annotations

import datetime
import time

from . import exceptions, models

STATUS_IDLE = 0
STATUS_FINISHED = 1
STATUS_RUNNING = 2

DEFAULT_POLL_INTERVAL = 2.0
DEFAULT_TIMEOUT = 120.0
# How long run() keeps polling for a run it just started to show up as
# running before deciding it never started.
_START_GRACE_SECONDS = 20.0
# Allowed difference between this machine's clock and the controller's
# when matching a history entry to the run just started.
_CLOCK_SLACK = datetime.timedelta(seconds=60)


def _base(prefix: str, site_id: str) -> str:
    return f'/openapi/v1/{prefix}/sites/{site_id}'


def _result(entry: dict, port_name: str = '') -> models.SpeedTestResult:
    when = entry.get('time')
    return models.SpeedTestResult(
        port=entry.get('portId'),
        port_name=entry.get('portName') or port_name,
        status=entry.get('status', STATUS_IDLE),
        progress=float(entry.get('progress') or 0.0),
        download_bps=int(entry.get('down') or 0),
        upload_bps=int(entry.get('up') or 0),
        latency_ms=entry.get('latency'),
        isp=entry.get('isp') or '',
        server_name=entry.get('serverName') or '',
        server_location=entry.get('serverLocation') or '',
        tested_at=datetime.datetime.fromtimestamp(when, datetime.timezone.utc) if when else None,
    )


def gateways(get_fn, prefix: str, site_id: str) -> list[models.SpeedTestGateway]:
    '''Every gateway in the site, whether it supports speed tests, and its
    WAN ports.'''
    result = get_fn(f'{_base(prefix, site_id)}/dashboard/gateway/isp/load') or {}
    out = []
    for gateway in result.get('data') or []:
        ports = [
            models.SpeedTestPort(
                port_uuid=p['portUuid'],
                port=p.get('port'),
                name=p.get('name') or '',
                online=p.get('onLineStatus') == 1,
                ip=p.get('ip') or '',
                max_bandwidth_mbps=p.get('maxBandwidth'),
            )
            for p in (gateway.get('ispInfo') or {}).get('ispArr') or []
            if p.get('portUuid')
        ]
        out.append(
            models.SpeedTestGateway(
                mac=gateway.get('mac', ''),
                name=gateway.get('name') or '',
                supports_speed_test=bool(gateway.get('supportSpeedTest')),
                ports=ports,
            )
        )
    return out


def gateway(get_fn, prefix: str, site_id: str, gateway_mac: str) -> models.SpeedTestGateway:
    '''One gateway from gateways().

    Raises:
        exceptions.NotSupported: no such gateway in the site, or it can't
            run speed tests (older model/firmware).
    '''
    found = next((g for g in gateways(get_fn, prefix, site_id) if g.mac == gateway_mac), None)
    if found is None:
        raise exceptions.NotSupported(f"No gateway {gateway_mac} in site {site_id}")
    if not found.supports_speed_test:
        raise exceptions.NotSupported(f"Gateway {gateway_mac} doesn't support speed tests")
    return found


def start(post_fn, prefix: str, site_id: str, gateway_mac: str, port_uuids: list[str]) -> None:
    '''Start a speed test on `port_uuids` (SpeedTestPort.port_uuid). Returns
    as soon as the controller has accepted it - see progress().'''
    if not port_uuids:
        raise ValueError("port_uuids must name at least one WAN port")
    post_fn(
        f'{_base(prefix, site_id)}/gateways/{gateway_mac}/speedTest',
        json_body={'portUuidList': list(port_uuids)},
    )


def progress(get_fn, prefix: str, site_id: str, gateway_mac: str) -> models.SpeedTestProgress:
    '''The gateway's current (or just-finished) run.'''
    result = get_fn(f'{_base(prefix, site_id)}/gateways/{gateway_mac}/speedTestResult') or {}
    return models.SpeedTestProgress(
        status=result.get('status', STATUS_IDLE),
        results=[_result(r) for r in result.get('portSpeedResults') or []],
    )


def history(
    post_fn,
    prefix: str,
    site_id: str,
    gateway_mac: str,
    port_uuid: str,
    page: int = 1,
    page_size: int = 10,
) -> list[models.SpeedTestResult]:
    '''Finished runs on one WAN port, newest first.'''
    result = (
        post_fn(
            f'{_base(prefix, site_id)}/gateways/{gateway_mac}/speedTestResult/dateList',
            json_body={'portUuid': port_uuid, 'currentPage': page, 'currentPageSize': page_size},
        )
        or {}
    )
    return [_result(r) for r in result.get('data') or []]


def run(
    get_fn,
    post_fn,
    prefix: str,
    site_id: str,
    gateway_mac: str,
    port_uuids: list[str] | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL,
    timeout: float = DEFAULT_TIMEOUT,
    sleep=time.sleep,
    clock=time.monotonic,
) -> list[models.SpeedTestResult]:
    '''Start a speed test and wait for it to finish. `port_uuids` defaults
    to every online WAN port.

    Raises:
        exceptions.NotSupported: see gateway(), or no WAN port is online.
        TimeoutError: the run didn't finish within `timeout` seconds (it
            may still finish on the controller - see history()).
    '''
    if port_uuids is None:
        found = gateway(get_fn, prefix, site_id, gateway_mac)
        port_uuids = [p.port_uuid for p in found.ports if p.online]
        if not port_uuids:
            raise exceptions.NotSupported(f"Gateway {gateway_mac} has no online WAN port to test")
    started_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    start(post_fn, prefix, site_id, gateway_mac, port_uuids)
    began = clock()
    seen_running = False
    while True:
        sleep(poll_interval)
        current = progress(get_fn, prefix, site_id, gateway_mac)
        if current.running:
            seen_running = True
        elif current.status == STATUS_FINISHED and current.results:
            return current.results
        elif seen_running:
            # Finished and already cleared between two polls: take this
            # run's entries from the history instead.
            latest = [
                history(post_fn, prefix, site_id, gateway_mac, uuid, page_size=1)
                for uuid in port_uuids
            ]
            results = [
                rows[0]
                for rows in latest
                if rows and rows[0].tested_at and rows[0].tested_at >= started_at - _CLOCK_SLACK
            ]
            if results:
                return results
            raise TimeoutError(f"Speed test on {gateway_mac} finished without a result")
        elif clock() - began > _START_GRACE_SECONDS:
            raise TimeoutError(f"Speed test on {gateway_mac} never started")
        if clock() - began > timeout:
            raise TimeoutError(f"Speed test on {gateway_mac} didn't finish within {timeout:g}s")


class SpeedTestMixin:
    '''Gateway speed test methods for a controller class with _get(),
    _post() and a `_api_prefix` ({org_id} / {omadac_id}) - see the module
    docstring for the protocol.'''

    _api_prefix: str

    def get_speed_test_gateways(self, site_id: str) -> list[models.SpeedTestGateway]:
        '''The site's gateways, whether each can run a speed test, and
        their WAN ports (with the port_uuid start_speed_test() needs).'''
        return gateways(self._get, self._api_prefix, site_id)

    def start_speed_test(self, site_id: str, gateway_mac: str, port_uuids: list[str]) -> None:
        '''Start a speed test on the given WAN ports and return at once -
        follow it with get_speed_test_progress(), or use run_speed_test().
        It saturates the link for ~40 s: calls in progress will suffer.'''
        start(self._post, self._api_prefix, site_id, gateway_mac, port_uuids)

    def get_speed_test_progress(self, site_id: str, gateway_mac: str) -> models.SpeedTestProgress:
        '''The gateway's current or just-finished speed test.'''
        return progress(self._get, self._api_prefix, site_id, gateway_mac)

    def get_speed_test_history(
        self,
        site_id: str,
        gateway_mac: str,
        port_uuid: str,
        page: int = 1,
        page_size: int = 10,
    ) -> list[models.SpeedTestResult]:
        '''Finished speed tests on one WAN port, newest first.'''
        return history(
            self._post, self._api_prefix, site_id, gateway_mac, port_uuid, page, page_size
        )

    def run_speed_test(
        self,
        site_id: str,
        gateway_mac: str,
        port_uuids: list[str] | None = None,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> list[models.SpeedTestResult]:
        '''Start a speed test (on every online WAN port by default) and
        block until it finishes (~40 s). See run() for what it raises.'''
        return run(
            self._get,
            self._post,
            self._api_prefix,
            site_id,
            gateway_mac,
            port_uuids,
            poll_interval,
            timeout,
        )
