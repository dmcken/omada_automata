'''Tests for the gateway speed test calls (_speed_test.py), on both
controller classes. Response shapes match a live Essential Controller
capture, with identifying values replaced by placeholders.'''

import datetime

import pytest
import requests

from omada_automata import _speed_test, exceptions
from omada_automata.essential import EssentialController
from omada_automata.onpremise import OnPremiseController

BASE_URL = 'https://use1-api-omada-essential-controller.tplinkcloud.com'
ORG_ID = '0000000000000000000000000000000'
SITE_ID = 'site-1'
MAC = 'AA-BB-CC-DD-EE-FF'
WAN1 = '1_00000000000000000000000000000001'
WAN3 = '3_00000000000000000000000000000003'
API = f'{BASE_URL}/openapi/v1/{ORG_ID}/sites/{SITE_ID}'


def _envelope(result):
    return {'errorCode': 0, 'msg': 'Success.', 'result': result}


def _controller():
    controller = EssentialController(
        session=requests.Session(),
        org_id=ORG_ID,
        base_url=BASE_URL,
        csrf_token='fake-csrf-token',
    )
    controller._shiro_login_done = True
    return controller


ISP_LOAD = {
    'data': [
        {
            'mac': MAC,
            'name': 'GW',
            'status': 1,
            'supportSpeedTest': True,
            'ispInfo': {
                'type': 0,
                'ispArr': [
                    {
                        'name': '2.5G WAN1',
                        'port': 1,
                        'portUuid': WAN1,
                        'onLineStatus': 1,
                        'ip': '192.0.2.10',
                        'maxBandwidth': 2500,
                        'status': 2,
                        'downloadSpeed': '0.0',
                        'uploadSpeed': '0.0',
                        'ipv4Proto': 'dhcp',
                    },
                    {
                        'name': 'WAN/LAN3',
                        'port': 3,
                        'portUuid': WAN3,
                        'onLineStatus': 0,
                        'ip': '',
                        'maxBandwidth': 1000,
                    },
                ],
            },
        }
    ]
}

RUNNING = {
    'status': 2,
    'portSpeedResults': [
        {
            'portId': 1,
            'portName': '2.5G WAN1',
            'status': 2,
            'progress': 1.0,
            'down': 674333544,
            'up': 0,
            'latency': 2,
            'isp': 'Example ISP',
            'serverName': 'Example Server',
            'serverLocation': 'Example City',
            'time': 1796787951,
            'virtualWanEntryId': 0,
        }
    ],
}
FINISHED = {
    'status': 1,
    'portSpeedResults': [
        {
            **RUNNING['portSpeedResults'][0],
            'status': 1,
            'progress': 2.0,
            'up': 682280368,
            'time': 1796787969,
        }
    ],
}
IDLE = {'status': 0, 'portSpeedResults': []}


class TestGateways:
    def test_parses_gateways_and_ports(self, requests_mock):
        requests_mock.get(f'{API}/dashboard/gateway/isp/load', json=_envelope(ISP_LOAD))
        [gateway] = _controller().get_speed_test_gateways(SITE_ID)
        assert gateway.mac == MAC
        assert gateway.supports_speed_test
        assert [(p.port_uuid, p.name, p.online, p.max_bandwidth_mbps) for p in gateway.ports] == [
            (WAN1, '2.5G WAN1', True, 2500),
            (WAN3, 'WAN/LAN3', False, 1000),
        ]

    def test_gateway_without_support(self, requests_mock):
        data = {'data': [{**ISP_LOAD['data'][0], 'supportSpeedTest': False}]}
        requests_mock.get(f'{API}/dashboard/gateway/isp/load', json=_envelope(data))
        with pytest.raises(exceptions.NotSupported):
            _speed_test.gateway(_controller()._get, ORG_ID, SITE_ID, MAC)

    def test_unknown_gateway(self, requests_mock):
        requests_mock.get(f'{API}/dashboard/gateway/isp/load', json=_envelope(ISP_LOAD))
        with pytest.raises(exceptions.NotSupported):
            _speed_test.gateway(_controller()._get, ORG_ID, SITE_ID, '11-22-33-44-55-66')


class TestStartProgressHistory:
    def test_start_posts_the_port_list(self, requests_mock):
        route = requests_mock.post(
            f'{API}/gateways/{MAC}/speedTest', json=_envelope({'deviceMac': MAC})
        )
        _controller().start_speed_test(SITE_ID, MAC, [WAN1])
        assert route.last_request.json() == {'portUuidList': [WAN1]}
        assert route.last_request.headers['Csrf-Token'] == 'fake-csrf-token'

    def test_start_needs_a_port(self):
        with pytest.raises(ValueError):
            _controller().start_speed_test(SITE_ID, MAC, [])

    def test_progress_while_running(self, requests_mock):
        requests_mock.get(f'{API}/gateways/{MAC}/speedTestResult', json=_envelope(RUNNING))
        progress = _controller().get_speed_test_progress(SITE_ID, MAC)
        assert progress.running
        [result] = progress.results
        assert (result.port, result.port_name, result.running, result.progress) == (
            1,
            '2.5G WAN1',
            True,
            1.0,
        )
        assert (result.download_bps, result.download_mbps, result.upload_mbps) == (
            674333544,
            674.3,
            0.0,
        )
        assert result.latency_ms == 2
        expected = datetime.datetime.fromtimestamp(1796787951, datetime.timezone.utc)
        assert result.tested_at == expected

    def test_history(self, requests_mock):
        rows = {
            'currentPage': 1,
            'currentSize': 10,
            'totalRows': 1,
            'data': [
                {
                    'down': 674481200,
                    'up': 674114088,
                    'latency': 2,
                    'portId': 1,
                    'status': 1,
                    'isp': 'Example ISP',
                    'serverName': 'Example Server',
                    'serverLocation': 'Example City',
                    'time': 1796785953,
                    'virtualWanEntryId': 0,
                },
            ],
        }
        route = requests_mock.post(
            f'{API}/gateways/{MAC}/speedTestResult/dateList', json=_envelope(rows)
        )
        [result] = _controller().get_speed_test_history(SITE_ID, MAC, WAN1, page_size=5)
        assert route.last_request.json() == {
            'portUuid': WAN1,
            'currentPage': 1,
            'currentPageSize': 5,
        }
        assert (result.download_mbps, result.upload_mbps, result.port_name, result.running) == (
            674.5,
            674.1,
            '',
            False,
        )

    def test_api_error_is_raised(self, requests_mock):
        requests_mock.get(
            f'{API}/gateways/{MAC}/speedTestResult', json={'errorCode': -1001, 'msg': 'Bad'}
        )
        with pytest.raises(exceptions.ApiError):
            _controller().get_speed_test_progress(SITE_ID, MAC)


class TestRun:
    def _run(self, controller, **kwargs):
        ticks = iter(range(0, 10_000, 2))
        return _speed_test.run(
            controller._get,
            controller._post,
            ORG_ID,
            SITE_ID,
            MAC,
            sleep=lambda s: None,
            clock=lambda: next(ticks),
            **kwargs,
        )

    def test_runs_on_the_online_ports_until_finished(self, requests_mock):
        requests_mock.get(f'{API}/dashboard/gateway/isp/load', json=_envelope(ISP_LOAD))
        start = requests_mock.post(
            f'{API}/gateways/{MAC}/speedTest', json=_envelope({'deviceMac': MAC})
        )
        requests_mock.get(
            f'{API}/gateways/{MAC}/speedTestResult',
            [
                {'json': _envelope(IDLE)},
                {'json': _envelope(RUNNING)},
                {'json': _envelope(FINISHED)},
            ],
        )
        [result] = self._run(_controller())
        assert start.last_request.json() == {'portUuidList': [WAN1]}
        assert (result.download_mbps, result.upload_mbps) == (674.3, 682.3)

    def test_finished_and_cleared_between_polls_uses_history(self, requests_mock):
        requests_mock.post(f'{API}/gateways/{MAC}/speedTest', json=_envelope({'deviceMac': MAC}))
        requests_mock.get(
            f'{API}/gateways/{MAC}/speedTestResult',
            [
                {'json': _envelope(RUNNING)},
                {'json': _envelope(IDLE)},
            ],
        )
        now = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
        requests_mock.post(
            f'{API}/gateways/{MAC}/speedTestResult/dateList',
            json=_envelope(
                {
                    'data': [
                        {
                            'down': 5_000_000,
                            'up': 1_000_000,
                            'latency': 9,
                            'portId': 1,
                            'status': 1,
                            'time': now,
                        },
                    ]
                }
            ),
        )
        [result] = self._run(_controller(), port_uuids=[WAN1])
        assert (result.download_mbps, result.upload_mbps) == (5.0, 1.0)

    def test_never_starting_times_out(self, requests_mock):
        requests_mock.post(f'{API}/gateways/{MAC}/speedTest', json=_envelope({'deviceMac': MAC}))
        requests_mock.get(f'{API}/gateways/{MAC}/speedTestResult', json=_envelope(IDLE))
        with pytest.raises(TimeoutError, match='never started'):
            self._run(_controller(), port_uuids=[WAN1])

    def test_running_too_long_times_out(self, requests_mock):
        requests_mock.post(f'{API}/gateways/{MAC}/speedTest', json=_envelope({'deviceMac': MAC}))
        requests_mock.get(f'{API}/gateways/{MAC}/speedTestResult', json=_envelope(RUNNING))
        with pytest.raises(TimeoutError, match='within 30s'):
            self._run(_controller(), port_uuids=[WAN1], timeout=30)

    def test_no_online_port(self, requests_mock):
        data = {
            'data': [
                {
                    **ISP_LOAD['data'][0],
                    'ispInfo': {'ispArr': [ISP_LOAD['data'][0]['ispInfo']['ispArr'][1]]},
                }
            ]
        }
        requests_mock.get(f'{API}/dashboard/gateway/isp/load', json=_envelope(data))
        with pytest.raises(exceptions.NotSupported):
            self._run(_controller())


class TestOnPremise:
    def test_uses_the_omadac_prefix(self, requests_mock):
        base = 'https://use1-api-omada-controller-connector.tplinkcloud.com/omadac/0000'
        omadac = 'fake-omadac-id'
        controller = OnPremiseController(
            session=requests.Session(),
            device_id='0000',
            omadac_id=omadac,
            connector_base=base,
            csrf_token='fake-csrf-token',
        )
        route = requests_mock.get(
            f'{base}/openapi/v1/{omadac}/sites/{SITE_ID}/gateways/{MAC}/speedTestResult',
            json=_envelope(FINISHED),
        )
        assert not controller.get_speed_test_progress(SITE_ID, MAC).running
        assert route.called
