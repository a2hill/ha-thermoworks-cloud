"""Domain types for the Thermoworks Cloud integration.

The coordinator parses each API response into these types once per update. They describe
devices, their channels and fan accessories, and know nothing about Home Assistant entities.
Each entity picks what it needs from them in its own `parse` method (see `entity.py`).

- A device needs a serial, and a channel needs a number and units. Anything without them is
  rejected here, so nothing downstream checks for them again. Everything else is optional,
  because devices don't all report the same fields.
- The `thermoworks_cloud` library accepts anything the API sends. This is where the
  integration narrows it down: values from a known set, like units and fan states, become
  enums, and values this integration doesn't handle become None.
- Where a rule decides a value, like whether a reading is valid, the rule runs here and only
  its result is stored. Every entity gets the same answer, and none can use the raw value
  instead. Fields shown as reported, like a channel's `status`, are kept as they are.
- Every type with entities carries a `device_key`, which is how its entities find it again,
  and an `ha_device_identifier`, the Home Assistant device they attach to. Both are worked
  out once here.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
import logging

from homeassistant.helpers.device_registry import format_mac
from homeassistant.util import dt as dt_util
from thermoworks_cloud.models import (
    Alarm,
    ChannelStatus,
    Device,
    DeviceChannel,
    Fan,
    FanState,
    MinMaxReading,
)

from .exceptions import MissingRequiredAttributeError

_LOGGER: logging.Logger = logging.getLogger(__package__)


class Unit(StrEnum):
    """Units the API reports that this integration handles, by their API value."""

    FAHRENHEIT = "F"
    CELSIUS = "C"
    HUMIDITY = "H"

    @classmethod
    def parse(cls, value: str | None) -> "Unit | None":
        """Return the unit for an API value, or None if this integration doesn't handle it."""
        try:
            return cls(value) if value is not None else None
        except ValueError:
            _LOGGER.debug("Unsupported unit %r", value)
            return None


class FanActivity(StrEnum):
    """What a fan accessory is doing. The values are the states Home Assistant shows."""

    PAUSED = "Paused"
    BLOWING = "Blowing"
    PULSING = "Pulsing"

    @classmethod
    def parse(cls, state: int | None) -> "FanActivity | None":
        """Return the activity for an API fan state.

        None if this integration doesn't handle it.
        """
        activities: dict[int, FanActivity] = {
            FanState.PAUSED: cls.PAUSED,
            FanState.BLOWING: cls.BLOWING,
            FanState.PULSING: cls.PULSING,
        }
        activity = activities.get(state) if state is not None else None
        if state is not None and activity is None:
            _LOGGER.debug("Unsupported fan state %r", state)
        return activity


def _as_utc(value: datetime | str | None) -> datetime | None:
    """Parse an API timestamp into an aware UTC datetime, or None if it can't be read."""
    if value is None:
        return None
    if not isinstance(value, datetime):
        value = dt_util.parse_datetime(str(value))
        if value is None:
            return None
    return dt_util.as_utc(value)


def _valid_reading(channel: DeviceChannel) -> float | None:
    """Return the channel's reading, or None if it isn't valid.

    A reading is valid unless it's missing, the channel is disabled, the probe has failed, or
    there's no probe. Missing metadata (None) doesn't count as a failure, only an explicit
    one does. The measurement and alarm entities all use this.
    """
    if (
        channel.value is None
        or channel.enabled is False
        or channel.probe_failed is True
        or channel.status == ChannelStatus.NO_PROBE
    ):
        return None
    return float(channel.value)


def _min_max_value(min_max: MinMaxReading | None) -> float | None:
    """Return the value of a channel's minimum or maximum, or None if it isn't reported."""
    if min_max is None or min_max.reading is None or min_max.reading.value is None:
        return None
    return float(min_max.reading.value)


@dataclass(frozen=True)
class ThermoworksAlarm:
    """A channel's high or low alarm."""

    enabled: bool | None
    alarming: bool | None
    value: float | None
    units: Unit | None

    @classmethod
    def from_api_alarm(cls, alarm: Alarm) -> "ThermoworksAlarm":
        """Parse an API alarm."""
        return cls(
            enabled=alarm.enabled,
            alarming=alarm.alarming,
            value=alarm.value,
            units=Unit.parse(alarm.units),
        )


@dataclass(frozen=True)
class ThermoworksChannel:
    """A device channel, such as a probe or humidity sensor."""

    # The key of the device this channel is on, in `ThermoworksData.devices`
    device_key: str
    # The device this channel's entities attach to in HA. Channels aren't devices of their own.
    ha_device_identifier: str
    number: str
    # None when the API reports a unit this integration doesn't handle
    units: Unit | None
    # The measurement, or None when the channel reports it can't be trusted
    reading: float | None
    status: str | None = None
    label: str | None = None
    # What the channel is, for example "computed" or "rfx meat sensor"
    channel_type: str | None = None
    alarm_high: ThermoworksAlarm | None = None
    alarm_low: ThermoworksAlarm | None = None
    id: str | None = None
    enabled: bool | None = None
    probe_failed: bool | None = None
    alarming: bool | None = None
    last_telemetry_saved: datetime | None = None
    last_seen: datetime | None = None
    # The lowest and highest readings since they were last reset in the ThermoWorks app, in
    # the channel's units
    minimum: float | None = None
    maximum: float | None = None

    @classmethod
    def from_api_channel(
        cls, channel: DeviceChannel, device: "ThermoworksDevice"
    ) -> "ThermoworksChannel":
        """Parse an API channel of this device.

        A channel with no number or units is rejected.
        """
        number, units = channel.number, channel.units
        if number is None or units is None:
            missing = [
                name for name, value in (("number", number), ("units", units)) if value is None
            ]
            raise MissingRequiredAttributeError(missing, cls)

        return cls(
            device_key=device.device_key,
            ha_device_identifier=device.ha_device_identifier,
            number=number,
            units=Unit.parse(units),
            reading=_valid_reading(channel),
            status=channel.status,
            label=channel.label,
            channel_type=channel.type,
            # None when the channel doesn't have that alarm
            alarm_high=(
                ThermoworksAlarm.from_api_alarm(channel.alarm_high)
                if channel.alarm_high is not None else None
            ),
            alarm_low=(
                ThermoworksAlarm.from_api_alarm(channel.alarm_low)
                if channel.alarm_low is not None else None
            ),
            id=channel.id,
            enabled=channel.enabled,
            probe_failed=channel.probe_failed,
            alarming=channel.alarming,
            last_telemetry_saved=channel.last_telemetry_saved,
            last_seen=channel.last_seen,
            minimum=_min_max_value(channel.minimum),
            maximum=_min_max_value(channel.maximum),
        )

    def display_name(self) -> str:
        """Return the display name of the channel."""
        # {user given name} (Ch. {channel number})
        return f"{self.label or "unnamed channel"} (Ch. {self.number})"

    @property
    def entity_name(self) -> str:
        """Return the name the channel's entities are named after, such as "Ch2".

        The ThermoWorks app cannot name every channel. A channel without a label is named
        "Ch" and its number, as the app shows it. An RFX MEAT probe's computed channel is the
        probe's reading (labelled "PROBE" or not at all), so it is named "Probe".
        """
        if self.channel_type == "computed":
            return "Probe"
        if self.label:
            return self.label
        return f"Ch{self.number}"


@dataclass(frozen=True)
class ThermoworksFan:
    """A fan accessory, such as a Billows, connected to a gateway.

    The API reports the fan as a field on its gateway, and it's kept on the gateway here
    too, like channels. It's still its own device in Home Assistant, so it has its own
    `ha_device_identifier`, and its entities attach to it like any other device.
    """

    # The key of the gateway this fan is connected to, in `ThermoworksData.devices`
    device_key: str
    # The identifier used to register it to HA, derived from the gateway's id since the API
    # does not give it an identifier of its own
    ha_device_identifier: str
    # The gateway's `ha_device_identifier`, the device it connects through
    gateway_ha_device_identifier: str
    name: str
    # The gateway's display units which determine the units for the fan
    display_units: Unit | None = None
    # Shown as reported, None when the fan doesn't say
    connected: bool | None = None
    activity: FanActivity | None = None
    set_temp: int | None = None
    fan_channel: str | None = None

    @classmethod
    def from_api_fan(cls, fan: Fan, gateway: "ThermoworksDevice") -> "ThermoworksFan":
        """Parse a fan from its gateway's API data."""
        return cls(
            device_key=gateway.device_key,
            ha_device_identifier=f"{gateway.ha_device_identifier}-fan",
            gateway_ha_device_identifier=gateway.ha_device_identifier,
            name=f"{gateway.label or gateway.display_name()} Fan",
            display_units=gateway.device_display_units,
            connected=fan.connected,
            activity=FanActivity.parse(fan.state),
            set_temp=fan.set_temp,
            fan_channel=fan.fan_channel,
        )


@dataclass(frozen=True)
class ThermoworksDevice:
    """A device on the account, such as a gateway or a standalone thermometer.

    Its channels, keyed by channel number, and its fan accessory, if it has one, are kept
    on it, as the API reports them.
    """

    serial: str
    device_id: str | None = None
    label: str | None = None
    device_name: str | None = None
    device_display_units: Unit | None = None
    firmware: str | None = None
    battery: float | None = None
    battery_state: str | None = None
    signal_strength: float | None = None
    last_seen: datetime | None = None
    transmit_interval_in_seconds: int | None = None
    channels: Mapping[str, ThermoworksChannel] = field(default_factory=dict)
    fan: ThermoworksFan | None = None

    @classmethod
    def from_api_device(
        cls, device: Device, api_channels: Iterable[DeviceChannel] = ()
    ) -> "ThermoworksDevice":
        """Parse an API device, its channels and its fan.

        A device with no serial is rejected. A channel that can't be parsed is logged and
        left out, without dropping the device.
        """
        if device.serial is None:
            raise MissingRequiredAttributeError(["serial"], cls)

        gateway = cls(
            serial=device.serial,
            device_id=device.device_id,
            label=device.label,
            device_name=device.device_name,
            device_display_units=Unit.parse(device.device_display_units),
            firmware=device.firmware,
            battery=device.battery,
            battery_state=device.battery_state,
            # The library's Wi-Fi/gateway RSSI abstraction, so it works for every device type
            signal_strength=device.signal_strength,
            last_seen=_as_utc(device.last_seen),
            # The library types it as a float, but it's a whole number of seconds
            transmit_interval_in_seconds=(
                int(device.transmit_interval_in_seconds)
                if device.transmit_interval_in_seconds is not None else None
            ),
        )

        # Channels and the fan take their identity from the device, so they're parsed after it
        channels: dict[str, ThermoworksChannel] = {}
        for api_channel in api_channels:
            try:
                channel = ThermoworksChannel.from_api_channel(api_channel, gateway)
            except MissingRequiredAttributeError as err:
                _LOGGER.error("Skipping channel %s (Ch. %s) for device %s, missing: %s",
                              api_channel.label or "unnamed channel", api_channel.number,
                              gateway.display_name(), ", ".join(err.missing_attributes))
                continue
            channels[channel.number] = channel

        fan = ThermoworksFan.from_api_fan(device.fan, gateway) if device.fan else None
        return replace(gateway, channels=channels, fan=fan)

    @property
    def device_key(self) -> str:
        """Return the key for this device in `ThermoworksData.devices`.

        Its `device_id`, or its serial if it has none.
        """
        return self.device_id if self.device_id else self.serial

    @property
    def ha_device_identifier(self) -> str:
        """Return the identifier this device is registered under in Home Assistant."""
        return format_mac(self.device_key)

    def display_name(self) -> str:
        """Return the display name of the device."""
        # {user given name} ({rfx gateway, rfx meat, node, etc.} - {usually serial number})
        return f"{self.label or "unnamed device"} ({self.device_name or "unknown device"} - {self.device_key})"
