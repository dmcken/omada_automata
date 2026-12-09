'''Firmware upgrade detection, from the device entries get_devices()
already returns (no extra API calls) on both Essential and on-premise
controllers.

Confirmed live across 122 devices in 12 Essential Controller
organizations (ER605/ER707-M2 gateways, ES206GP/ES220GMP/SG2206MP/
SG2210P switches, EAP610/EAP650/EAP720 access points), Dec 2026:
- `needUpgrade` (bool): the controller has newer firmware for the device.
- `latestVersion` (str): that firmware's short version, e.g. "6.3.2".
- `version` (str): the device's current short version, e.g. "1.0.7";
  `firmwareVersion` is the long form ("1.0.7 Build 20260718 Rel.11174").
- `fwDownload` (bool): false on every device seen, upgrading or not -
  presumably true while firmware is being downloaded; unconfirmed.
Disconnected devices still carry their last firmwareVersion, but
`needUpgrade` came back false for all of them even where connected
devices of the same model and version were flagged, so an offline
device's upgrade state is unknown rather than "up to date".

Starting an upgrade isn't supported yet (this needs the web UI's own
call, which hasn't been captured).
'''

from __future__ import annotations

from . import models
from .essential import device_status_label

_CONNECTED = 'Connected'


def firmware_status(device: dict) -> models.FirmwareStatus:
    '''Parse one get_devices() entry.'''
    label = device_status_label(device.get('status'))
    connected = label == _CONNECTED
    current = device.get('version') or (device.get('firmwareVersion') or '').split(' ')[0]
    return models.FirmwareStatus(
        mac=device.get('mac', ''),
        name=device.get('name') or '',
        model=device.get('model') or '',
        device_type=device.get('type') or '',
        status_label=label,
        firmware_version=device.get('firmwareVersion') or '',
        current_version=current,
        latest_version=device.get('latestVersion') or None,
        upgrade_available=None if not connected else bool(device.get('needUpgrade')),
        downloading=bool(device.get('fwDownload')),
    )


def upgrades_available(devices: list[dict]) -> list[models.FirmwareStatus]:
    '''The connected devices among `devices` (get_devices() entries) that
    have newer firmware available.'''
    statuses = (firmware_status(d) for d in devices)
    return [s for s in statuses if s.upgrade_available]
