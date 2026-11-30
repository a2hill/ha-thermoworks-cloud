"""Provides a local stand-in for the ThermoWorks API."""

from copy import deepcopy
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer
from thermoworks_cloud.models import ChannelStatus

TEST_API_KEY = "twk_test_key_id_test_secret"
TEST_ACCOUNT_ID = "test-account-id"
TEST_SERIAL = "12:34:56:78:90:AB"
TEST_ETAG = 'W/"test-etag"'

GET_ME_RESPONSE: dict[str, Any] = {
    "accountId": TEST_ACCOUNT_ID,
    "rateLimit": {"perMinute": 4, "perDay": 3000},
    "recommendedPollSeconds": 60,
}

# Actual response value structure, with the serial and labels replaced
GET_DEVICES_RESPONSE: dict[str, Any] = {
    "generatedAt": "2026-11-04T04:43:49.806Z",
    "devices": [
        {
            "id": TEST_SERIAL,
            "serial": TEST_SERIAL,
            "label": "Kitchen",
            "model": "node",
            "displayUnits": "F",
            "type": "datalogger",
            "firmware": "2.1.8-30",
            "locationId": None,
            "battery": 100,
            "batteryState": "discharging",
            "fan": None,
            "wifiSignal": -59,
            "gatewaySignal": None,
            "lastSeen": "2026-11-04T03:54:28.717Z",
            "nextExpectedConnection": None,
            "transmitIntervalSeconds": 3600,
            "channels": [
                {
                    "id": "1",
                    "number": 1,
                    "label": "Freezer",
                    "type": "Pro-Series",
                    "enabled": True,
                    "value": -10.3,
                    "units": "F",
                    "status": "NORMAL",
                    "probeFailed": False,
                    "alarming": False,
                    "alarmHigh": {"enabled": True, "value": 20, "alarming": False},
                    "alarmLow": {"enabled": True, "value": -12, "alarming": False},
                    "minimum": -13,
                    "maximum": 69.5,
                    "lastTelemetrySaved": "2026-11-04T03:55:17.000Z",
                    "lastSeen": "2026-11-04T03:54:28.717Z",
                }
            ],
        }
    ],
}


# Derived examples for channel-health behavior; not additional live captures.
# NO PROBE values come from the excerpt in issue #46, with representative surrounding data.
GET_DEVICES_NO_PROBE_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NO_PROBE_RESPONSE["devices"][0]["channels"][0].update({
    "status": ChannelStatus.NO_PROBE.value,
    "value": 76.8,
    "lastTelemetrySaved": "2026-09-09T12:49:36.000Z",
})
GET_DEVICES_FAILED_PROBE_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_FAILED_PROBE_RESPONSE["devices"][0]["channels"][0]["probeFailed"] = True
GET_DEVICES_NULL_READING_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NULL_READING_RESPONSE["devices"][0]["channels"][0]["value"] = None
GET_DEVICES_NULL_UNITS_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NULL_UNITS_RESPONSE["devices"][0]["channels"][0].update({
    "status": ChannelStatus.NO_PROBE.value,
    "units": None,
})
GET_DEVICES_NO_CHANNELS_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NO_CHANNELS_RESPONSE["devices"][0]["channels"] = []
GET_DEVICES_DISABLED_CHANNEL_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_DISABLED_CHANNEL_RESPONSE["devices"][0]["channels"][0]["enabled"] = False
GET_DEVICES_UNKNOWN_CHANNEL_METADATA_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
for _field in ("enabled", "probeFailed", "alarming", "lastTelemetrySaved", "lastSeen"):
    del GET_DEVICES_UNKNOWN_CHANNEL_METADATA_RESPONSE["devices"][0]["channels"][0][_field]
GET_DEVICES_DISTINCT_CHANNEL_ID_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_DISTINCT_CHANNEL_ID_RESPONSE["devices"][0]["channels"][0]["id"] = "opaque-channel-id"
GET_DEVICES_LOW_ALARM_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_LOW_ALARM_RESPONSE["devices"][0]["channels"][0].update({
    "status": ChannelStatus.LOW.value,
    "value": -13,
    "alarming": True,
})
GET_DEVICES_LOW_ALARM_RESPONSE["devices"][0]["channels"][0]["alarmLow"]["alarming"] = True
GET_DEVICES_NO_MIN_MAX_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NO_MIN_MAX_RESPONSE["devices"][0]["channels"][0].update({
    "minimum": None,
    "maximum": None,
})


class ApiTestObject:
    """A real HTTP server that answers like the ThermoWorks API."""

    def __init__(self) -> None:
        """Create the server, which responds successfully until told otherwise."""
        app = web.Application()
        app.router.add_get("/api/v1/me", self._get_me)
        app.router.add_get("/api/v1/devices", self._get_devices)
        self.server = TestServer(app)
        self.devices_requests: list[web.Request] = []
        self.me_status = 200
        self.devices_status = 200
        self.devices_headers: dict[str, str] = {}
        self.devices_body: dict[str, Any] | None = GET_DEVICES_RESPONSE

    @property
    def base_url(self) -> str:
        """Return the root URL of the API."""
        return str(self.server.make_url("/api"))

    def respond_to_devices(
        self,
        status: int = 200,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Set the response to future requests for devices."""
        self.devices_status = status
        self.devices_body = body
        self.devices_headers = headers or {}

    async def _get_me(self, request: web.Request) -> web.Response:
        if self.me_status != 200:
            return web.json_response({"error": {"code": "test"}}, status=self.me_status)
        if request.headers.get("Authorization") != f"Bearer {TEST_API_KEY}":
            return web.json_response({"error": {"code": "invalid_api_key"}}, status=401)
        return web.json_response(GET_ME_RESPONSE)

    async def _get_devices(self, request: web.Request) -> web.Response:
        self.devices_requests.append(request)
        if self.devices_body is None:
            return web.Response(status=self.devices_status, headers=self.devices_headers)
        return web.json_response(
            self.devices_body, status=self.devices_status, headers=self.devices_headers
        )
GET_DEVICES_CHARGING_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_CHARGING_RESPONSE["devices"][0]["batteryState"] = "charging"
# The battery reading drops out while other device and channel values keep changing
GET_DEVICES_NULL_BATTERY_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NULL_BATTERY_RESPONSE["devices"][0].update({"battery": None, "wifiSignal": -70})
GET_DEVICES_NULL_BATTERY_RESPONSE["devices"][0]["channels"][0]["value"] = 5.0
GET_DEVICES_NO_DEVICES_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_NO_DEVICES_RESPONSE["devices"] = []
# Fan shape from the library's RFX gateway capture
GET_DEVICES_FAN_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_FAN_RESPONSE["devices"][0]["fan"] = {
    "connected": True, "channel": "1", "setTemp": 275, "state": 1,
}
GET_DEVICES_UNLABELED_FAN_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_UNLABELED_FAN_RESPONSE["devices"][0]["label"] = None
# The device was renamed in the ThermoWorks app and got a firmware update
GET_DEVICES_UPDATED_DETAILS_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_UPDATED_DETAILS_RESPONSE["devices"][0].update({"label": "Pantry", "firmware": "2.2.0"})
# A connected fan that doesn't say what it's doing
GET_DEVICES_FAN_NO_STATE_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_FAN_NO_STATE_RESPONSE["devices"][0]["fan"]["state"] = None
# A fan that doesn't say whether it's connected
GET_DEVICES_FAN_NO_CONNECTION_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_FAN_NO_CONNECTION_RESPONSE["devices"][0]["fan"]["connected"] = None
# Channel labels in different cases, a humidity channel, and missing or empty labels
GET_DEVICES_NAMING_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
_channel = GET_DEVICES_NAMING_RESPONSE["devices"][0]["channels"][0]
GET_DEVICES_NAMING_RESPONSE["devices"][0]["channels"] = [
    {**_channel, "number": 1, "id": "1", "label": "PORK Shoulder"},
    {**_channel, "number": 2, "id": "2", "label": "dry box", "units": "H", "value": 50},
    {**_channel, "number": 3, "id": "3", "label": None},
    {**_channel, "number": 4, "id": "4", "label": ""},
]
# A device whose id isn't its serial
GET_DEVICES_DISTINCT_DEVICE_ID_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_DISTINCT_DEVICE_ID_RESPONSE["devices"][0]["id"] = "AABBCCDDEEFF"
# A device with no id, identified by its serial
GET_DEVICES_NO_DEVICE_ID_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_NO_DEVICE_ID_RESPONSE["devices"][0]["id"] = None
# Alarms with units, one going off
GET_DEVICES_ALARMS_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_ALARMS_RESPONSE["devices"][0]["channels"][0].update({
    "alarmHigh": {"enabled": True, "value": 20, "alarming": False, "units": "F"},
    "alarmLow": {"enabled": True, "value": -12, "alarming": True, "units": "F"},
})
# A disabled alarm still reports alarming
GET_DEVICES_DISABLED_ALARM_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_DISABLED_ALARM_RESPONSE["devices"][0]["channels"][0]["alarmHigh"] = {
    "enabled": False, "value": 20, "alarming": True, "units": "F",
}
# The gateway stops reporting which temperature unit it displays
GET_DEVICES_FAN_NO_DISPLAY_UNITS_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_FAN_NO_DISPLAY_UNITS_RESPONSE["devices"][0]["displayUnits"] = None
GET_DEVICES_FAN_DISCONNECTED_RESPONSE = deepcopy(GET_DEVICES_FAN_RESPONSE)
GET_DEVICES_FAN_DISCONNECTED_RESPONSE["devices"][0]["fan"]["connected"] = False
# An RFX MEAT probe: a computed channel for the probe, with its alarms on, and sensors along
# the probe with no labels and alarms the ThermoWorks app cannot set
GET_DEVICES_RFX_MEAT_RESPONSE = deepcopy(GET_DEVICES_RESPONSE)
GET_DEVICES_RFX_MEAT_RESPONSE["devices"][0].update(
    {"model": "rfx meat", "type": "rfx", "label": "RFX Probe Red"}
)
_channel = GET_DEVICES_RFX_MEAT_RESPONSE["devices"][0]["channels"][0]
_alarm_off = {"enabled": False, "value": 165, "alarming": False}
GET_DEVICES_RFX_MEAT_RESPONSE["devices"][0]["channels"] = [
    {**_channel, "number": 0, "id": "0", "label": "PROBE", "type": "computed"},
    *(
        {
            **_channel, "number": number, "id": str(number), "label": None,
            "type": "rfx meat sensor", "alarmHigh": _alarm_off,
            "alarmLow": {**_alarm_off, "value": 32},
        }
        for number in range(1, 5)
    ),
]
