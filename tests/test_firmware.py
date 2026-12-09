'''Tests for firmware upgrade detection (firmware.py), against
get_devices() entries shaped like a live capture.'''

import omada_automata
from omada_automata.firmware import firmware_status, upgrades_available

SWITCH = {
    'type': 'switch',
    'model': 'ES206GP',
    'name': 'SW-1',
    'mac': 'AA-BB-CC-DD-EE-01',
    'status': 14,
    'firmwareVersion': '1.0.7 Build 20260718 Rel.11174',
    'version': '1.0.7',
    'latestVersion': '6.3.2',
    'needUpgrade': True,
    'fwDownload': False,
}
GATEWAY = {
    'type': 'gateway',
    'model': 'ER605',
    'name': 'GW-1',
    'mac': 'AA-BB-CC-DD-EE-02',
    'status': 14,
    'firmwareVersion': '2.4.5 Build 20260721 Rel.81048',
    'version': '2.4.5',
    'latestVersion': '2.4.5',
    'needUpgrade': False,
    'fwDownload': False,
}
OFFLINE = {
    'type': 'ap',
    'model': 'EAP650',
    'name': 'AP-1',
    'mac': 'AA-BB-CC-DD-EE-03',
    'status': 0,
    'firmwareVersion': '1.3.6 Build 20260306 Rel. 14246',
    'needUpgrade': False,
}


def test_upgrade_available():
    status = firmware_status(SWITCH)
    assert status.upgrade_available is True
    assert (status.current_version, status.latest_version) == ('1.0.7', '6.3.2')
    assert (status.device_type, status.model, status.status_label) == (
        'switch',
        'ES206GP',
        'Connected',
    )
    assert status.firmware_version == '1.0.7 Build 20260718 Rel.11174'
    assert status.downloading is False


def test_up_to_date():
    assert firmware_status(GATEWAY).upgrade_available is False


def test_offline_device_is_unknown_not_up_to_date():
    status = firmware_status(OFFLINE)
    assert status.upgrade_available is None
    assert status.status_label == 'Disconnected'
    # No short `version` field: taken from the long form.
    assert status.current_version == '1.3.6'
    assert status.latest_version is None


def test_upgrades_available_lists_only_connected_devices_with_one():
    assert [s.mac for s in upgrades_available([SWITCH, GATEWAY, OFFLINE])] == ['AA-BB-CC-DD-EE-01']


def test_exported_at_package_level():
    assert omada_automata.firmware_status is firmware_status
    assert omada_automata.upgrades_available is upgrades_available
