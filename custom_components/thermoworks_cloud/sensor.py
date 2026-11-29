"""Sensors for Thermoworks devices, their channels and fan accessories.

To add a sensor, subclass the base class for its source (`DeviceSensor`, `ChannelSensor` or
`FanSensor`) and add it to `SENSORS` at the end of the file. `entity.py` explains how
entities work.
"""
from abc import abstractmethod
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any

from homeassistant.components.sensor import (
    ENTITY_ID_FORMAT,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import ThermoworksCoordinator
from .entity import (
    ChannelDescription,
    ThermoworksChannelEntity,
    ThermoworksDeviceEntity,
    ThermoworksFanEntity,
    View,
)
from .models import (
    FanActivity,
    ThermoworksAlarm,
    ThermoworksChannel,
    ThermoworksDevice,
    ThermoworksFan,
    Unit,
)

_LOGGER: logging.Logger = logging.getLogger(__package__)

# Home Assistant's unit for each unit the integration handles
HA_UNITS: dict[Unit, str] = {
    Unit.FAHRENHEIT: UnitOfTemperature.FAHRENHEIT,
    Unit.CELSIUS: UnitOfTemperature.CELSIUS,
    Unit.HUMIDITY: PERCENTAGE,
}
TEMPERATURE_UNITS = (Unit.FAHRENHEIT, Unit.CELSIUS)


def _device_class(unit: str) -> SensorDeviceClass:
    """Return the device class of a channel value in one of the units in `HA_UNITS`."""
    return SensorDeviceClass.HUMIDITY if unit == PERCENTAGE else SensorDeviceClass.TEMPERATURE


def _channel_attributes(channel: ThermoworksChannel) -> dict[str, Any]:
    """Return the channel metadata shown on its measurement sensors."""
    return {
        "channel_id": channel.id,
        "status": channel.status,
        "enabled": channel.enabled,
        "probe_failed": channel.probe_failed,
        "alarming": channel.alarming,
        "last_telemetry_saved": (
            channel.last_telemetry_saved.isoformat() if channel.last_telemetry_saved else None
        ),
        "last_seen": channel.last_seen.isoformat() if channel.last_seen else None,
    }


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add sensors for passed config_entry in HA."""

    coordinator: ThermoworksCoordinator = hass.data[DOMAIN][
        config_entry.entry_id
    ].coordinator

    new_entities: list[SensorEntity] = []
    for device in coordinator.data.devices.values():
        for device_channel in device.channels.values():
            if device_channel.units is None:
                _LOGGER.warning(
                    "Device %s channel %s reports a unit this integration doesn't handle, so "
                    "it has no measurement sensor. The unit is in the debug log.",
                    device.display_name(),
                    device_channel.display_name(),
                )

        # SENSORS is at the end of the file, after the classes it lists
        for sensor in SENSORS:
            new_entities.extend(sensor.build_all(hass, coordinator, device))

    async_add_entities(new_entities)


class DeviceSensor[R](ThermoworksDeviceEntity[R], SensorEntity):
    """Base class for sensors on the device itself."""

    entity_id_format = ENTITY_ID_FORMAT

    _attr_has_entity_name = True


@dataclass(frozen=True)
class BatteryState:
    """Battery level, and whether it's charging."""

    level: float
    charging: bool


class BatterySensor(DeviceSensor[BatteryState]):
    """Battery level of the device, with a charging icon while it charges."""

    suffix = "battery"

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-device-classes
    _attr_device_class = SensorDeviceClass.BATTERY

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-state-classes
    _attr_state_class = SensorStateClass.MEASUREMENT

    # Naming
    # https://developers.home-assistant.io/docs/core/entity#entity-naming
    # https://developers.home-assistant.io/docs/internationalization/core/#name-of-entities
    _attr_translation_key = "battery"

    # API data is in percent with no decimal place
    # https://developers.home-assistant.io/docs/core/entity/sensor#properties
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 0

    def _unique_id(self) -> str:
        # Created without the suffix
        return f"{DOMAIN}-{self._ha_device_identifier}"

    @classmethod
    def parse(cls, device: ThermoworksDevice) -> View[BatteryState, None] | None:
        if device.battery is None:
            return None
        return View(
            entity_state=BatteryState(
                level=float(device.battery), charging=device.battery_state == "charging"
            ),
            description=None,
        )

    def _apply(self, entity_state: BatteryState) -> None:
        self._attr_native_value = entity_state.level
        # Only handle charging, as HA doesn't natively support a charging icon
        self._attr_icon = "mdi:battery-charging-100" if entity_state.charging else None

    def _on_unavailable(self) -> None:
        # HA shows the icon while unavailable, and the battery may no longer be charging
        self._attr_icon = None


class SignalSensor(DeviceSensor[float]):
    """Signal strength of the device's connection, in dBm."""

    suffix = "signal"

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-device-classes
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-state-classes
    _attr_state_class = SensorStateClass.MEASUREMENT

    _attr_translation_key = "signal"

    # API data is in negative decibels with no decimal place
    # https://developers.home-assistant.io/docs/core/entity/sensor#properties
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_suggested_display_precision = 0

    @classmethod
    def parse(cls, device: ThermoworksDevice) -> View[float, None] | None:
        signal = device.signal_strength
        if signal is None:
            return None
        return View(entity_state=float(signal), description=None)

    def _apply(self, entity_state: float) -> None:
        self._attr_native_value = entity_state


class LastSeenSensor(DeviceSensor[datetime]):
    """When the device last contacted ThermoWorks Cloud."""

    suffix = "last-seen"

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "last_seen"

    @classmethod
    def parse(cls, device: ThermoworksDevice) -> View[datetime, None] | None:
        # Already parsed into UTC by the device model
        last_seen = device.last_seen
        if last_seen is None:
            return None
        return View(entity_state=last_seen, description=None)

    def _apply(self, entity_state: datetime) -> None:
        self._attr_native_value = entity_state


class TransmitIntervalSensor(DeviceSensor[int]):
    """How often the device sends readings, in seconds."""

    suffix = "transmit-interval"

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_translation_key = "transmit_interval"

    @classmethod
    def parse(cls, device: ThermoworksDevice) -> View[int, None] | None:
        interval = device.transmit_interval_in_seconds
        if interval is None:
            return None
        return View(entity_state=interval, description=None)

    def _apply(self, entity_state: int) -> None:
        self._attr_native_value = entity_state


class FanSensor[R, D = None](ThermoworksFanEntity[R, D], SensorEntity):
    """Base class for Thermoworks fan accessory sensors.

    Created for every fan, but only available while it's connected, since a disconnected
    fan still reports its last state and set temperature, which aren't current.
    """

    entity_id_format = ENTITY_ID_FORMAT

    _attr_has_entity_name = True


@dataclass(frozen=True)
class FanStatus:
    """What a connected fan is doing. None if it doesn't say, shown as unknown."""

    activity: FanActivity | None


class FanStateSensor(FanSensor[FanStatus]):
    """What the fan is doing: paused, blowing or pulsing."""

    suffix = "state"

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [activity.value for activity in FanActivity]
    _attr_translation_key = "fan_state"

    @classmethod
    def parse(cls, fan: ThermoworksFan) -> View[FanStatus, None]:
        if fan.connected is not True:
            return View(entity_state=None, description=None)
        return View(entity_state=FanStatus(fan.activity), description=None)

    def _apply(self, entity_state: FanStatus) -> None:
        activity = entity_state.activity
        self._attr_native_value = activity.value if activity is not None else None


@dataclass(frozen=True)
class FanSetpoint:
    """A connected fan's set temperature, None if it doesn't say, and the channel it follows."""

    temperature: int | None
    fan_channel: str | None


@dataclass(frozen=True)
class FanSetTemperatureDescription:
    """The temperature unit the gateway displays, which the fan's set temperature is in."""

    unit: str


class FanSetTemperatureSensor(FanSensor[FanSetpoint, FanSetTemperatureDescription]):
    """The temperature the fan is set to hold."""

    suffix = "set-temperature"

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_suggested_display_precision = 0
    _attr_translation_key = "fan_set_temperature"

    @classmethod
    def parse(
        cls, fan: ThermoworksFan
    ) -> View[FanSetpoint, FanSetTemperatureDescription] | None:
        # Without a temperature unit the set temperature can't be shown correctly. An
        # existing entity becomes unavailable and keeps its last unit, rather than
        # switching to a plain number, which HA would treat as a unit change.
        unit = fan.display_units
        if unit is None or unit not in TEMPERATURE_UNITS:
            return None
        return View(
            entity_state=(
                FanSetpoint(fan.set_temp, fan.fan_channel) if fan.connected is True else None
            ),
            description=FanSetTemperatureDescription(unit=HA_UNITS[unit]),
        )

    def _describe(self, description: FanSetTemperatureDescription) -> None:
        self._attr_native_unit_of_measurement = description.unit

    def _apply(self, entity_state: FanSetpoint) -> None:
        self._attr_native_value = entity_state.temperature
        self._attr_extra_state_attributes = (
            {"channel": entity_state.fan_channel} if entity_state.fan_channel is not None else {}
        )


class ChannelSensor[R, D: ChannelDescription = ChannelDescription](
    ThermoworksChannelEntity[R, D], SensorEntity
):
    """Base class for thermoworks channel sensors."""

    entity_id_format = ENTITY_ID_FORMAT

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-state-classes
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = True

    # API data is given at higher precision, but that isn't needed
    # https://developers.home-assistant.io/docs/core/entity/sensor#properties
    _attr_suggested_display_precision = 1

    def _describe(self, description: D) -> None:
        # Named after the channel, not the device
        self._attr_name = description.name.capitalize()
        self._attr_translation_placeholders = {"channel_name": description.name}


@dataclass(frozen=True)
class Measurement:
    """A channel's valid reading, and the channel metadata shown alongside it."""

    value: float
    attributes: dict[str, Any]


@dataclass(frozen=True)
class MeasurementDescription(ChannelDescription):
    """A channel's name, and the unit its measurement is in."""

    unit: str


class MeasurementSensor(ChannelSensor[Measurement, MeasurementDescription]):
    """Base class for sensors showing a channel's reading.

    Created from the channel's units, even before it has a reading, so a probe that
    isn't plugged in yet still gets its entity. It's available only with a valid reading.
    """

    # The reading's unit. The sensor only applies to channels in one of these.
    supported_units: tuple[Unit, ...]

    # Changes on device contact without a new measurement, which would bloat the recorder
    _unrecorded_attributes = frozenset({"last_seen"})

    def _unique_id(self) -> str:
        # Created without the suffix
        return f"{DOMAIN}-{self._ha_device_identifier}-{self._channel_number}"

    @classmethod
    def parse(
        cls, channel: ThermoworksChannel
    ) -> View[Measurement, MeasurementDescription] | None:
        units = channel.units
        if units is None or units not in cls.supported_units:
            return None
        measurement = None
        if channel.reading is not None:
            measurement = Measurement(
                value=channel.reading,
                # Source metadata, kept separate from Home Assistant's state update time
                attributes=_channel_attributes(channel),
            )
        return View(
            entity_state=measurement,
            description=MeasurementDescription(
                name=channel.display_name(), unit=HA_UNITS[units]
            ),
        )

    def _describe(self, description: MeasurementDescription) -> None:
        super()._describe(description)
        self._attr_native_unit_of_measurement = description.unit

    def _apply(self, entity_state: Measurement) -> None:
        self._attr_native_value = entity_state.value
        self._attr_extra_state_attributes = entity_state.attributes


class TemperatureSensor(MeasurementSensor):
    """Temperature reading from a channel's probe."""

    suffix = "temperature"
    supported_units = TEMPERATURE_UNITS

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-device-classes
    _attr_device_class = SensorDeviceClass.TEMPERATURE

    # Naming
    # https://developers.home-assistant.io/docs/core/entity#entity-naming
    # https://developers.home-assistant.io/docs/internationalization/core/#name-of-entities
    _attr_translation_key = "temperature"


class HumiditySensor(MeasurementSensor):
    """Humidity reading from a channel's sensor."""

    suffix = "humidity"
    supported_units = (Unit.HUMIDITY,)

    # https://developers.home-assistant.io/docs/core/entity/sensor/#available-device-classes
    _attr_device_class = SensorDeviceClass.HUMIDITY

    # Naming
    # https://developers.home-assistant.io/docs/core/entity#entity-naming
    # https://developers.home-assistant.io/docs/internationalization/core/#name-of-entities
    _attr_translation_key = "humidity"


@dataclass(frozen=True)
class AlarmThreshold:
    """An alarm's configured threshold, None if it isn't set, and whether it's on and going off."""

    value: float | None
    enabled: bool | None
    alarming: bool | None


@dataclass(frozen=True)
class AlarmThresholdDescription(ChannelDescription):
    """A channel's name, and the unit its alarm threshold is in."""

    unit: str


class AlarmThresholdSensor(ChannelSensor[AlarmThreshold, AlarmThresholdDescription]):
    """Base class for the threshold of a channel's high or low alarm.

    Each alarm set on a channel gets two entities: this sensor, showing the value the alarm
    is set to, and an alarm binary sensor (in `binary_sensor.py`), showing whether the
    reading has crossed it. The threshold is a setting, so this stays available without a
    reading, for example while a probe is unplugged.
    """

    _attr_suggested_display_precision = 0

    @classmethod
    @abstractmethod
    def _alarm(cls, channel: ThermoworksChannel) -> ThermoworksAlarm | None:
        """Return the alarm this sensor shows."""

    @classmethod
    def parse(
        cls, channel: ThermoworksChannel
    ) -> View[AlarmThreshold, AlarmThresholdDescription] | None:
        alarm = cls._alarm(channel)
        if alarm is None:
            return None
        # The ThermoWorks API reports the unit on the channel, not on each alarm. A threshold
        # is compared with its channel's reading, so it's in the same unit.
        units = alarm.units or channel.units
        if units is None:
            # Not a unit HA knows. Like the measurement sensors, there's no entity, and an
            # existing one becomes unavailable and keeps its last unit.
            return None
        return View(
            entity_state=AlarmThreshold(alarm.value, alarm.enabled, alarm.alarming),
            description=AlarmThresholdDescription(
                name=channel.display_name(), unit=HA_UNITS[units]
            ),
        )

    def _describe(self, description: AlarmThresholdDescription) -> None:
        super()._describe(description)
        self._attr_native_unit_of_measurement = description.unit
        self._attr_device_class = _device_class(description.unit)

    def _apply(self, entity_state: AlarmThreshold) -> None:
        self._attr_native_value = entity_state.value
        self._attr_extra_state_attributes = {
            "enabled": entity_state.enabled,
            "alarming": entity_state.alarming,
        }


class HighAlarmThresholdSensor(AlarmThresholdSensor):
    """The channel's high alarm threshold."""

    suffix = "high-alarm-threshold"

    _attr_translation_key = "high_alarm_threshold"

    @classmethod
    def _alarm(cls, channel: ThermoworksChannel) -> ThermoworksAlarm | None:
        return channel.alarm_high

    def _describe(self, description: AlarmThresholdDescription) -> None:
        super()._describe(description)
        self._attr_name = f"{description.name} High Alarm Threshold"


class LowAlarmThresholdSensor(AlarmThresholdSensor):
    """The channel's low alarm threshold."""

    suffix = "low-alarm-threshold"

    _attr_translation_key = "low_alarm_threshold"

    @classmethod
    def _alarm(cls, channel: ThermoworksChannel) -> ThermoworksAlarm | None:
        return channel.alarm_low

    def _describe(self, description: AlarmThresholdDescription) -> None:
        super()._describe(description)
        self._attr_name = f"{description.name} Low Alarm Threshold"


@dataclass(frozen=True)
class MinMaxDescription(ChannelDescription):
    """A channel's name, and the unit its readings are in."""

    unit: str


class MinMaxSensor(ChannelSensor[float, MinMaxDescription]):
    """Base class for the lowest or highest reading on a channel.

    These are the MIN and MAX the ThermoWorks app shows for each probe. They cover the time
    since someone last reset them in the app, not all time, and the API doesn't say when that
    was. ThermoWorks' values are used rather than ones worked out from Home Assistant's
    history, which only has a reading per poll and so misses peaks between polls.

    Created for every channel, even before it has a value.
    """

    @classmethod
    @abstractmethod
    def _value(cls, channel: ThermoworksChannel) -> float | None:
        """Return the minimum or maximum this sensor shows."""

    @classmethod
    def parse(cls, channel: ThermoworksChannel) -> View[float, MinMaxDescription] | None:
        units = channel.units
        if units is None:
            # Not a unit HA knows, like the measurement and alarm threshold sensors
            return None
        return View(
            entity_state=cls._value(channel),
            # The API reports minimum and maximum in the channel's units
            description=MinMaxDescription(name=channel.display_name(), unit=HA_UNITS[units]),
        )

    def _describe(self, description: MinMaxDescription) -> None:
        super()._describe(description)
        self._attr_native_unit_of_measurement = description.unit
        self._attr_device_class = _device_class(description.unit)

    def _apply(self, entity_state: float) -> None:
        self._attr_native_value = entity_state


class MinimumSensor(MinMaxSensor):
    """The channel's lowest reading since it was last reset."""

    suffix = "minimum"

    _attr_translation_key = "minimum"

    @classmethod
    def _value(cls, channel: ThermoworksChannel) -> float | None:
        return channel.minimum

    def _describe(self, description: MinMaxDescription) -> None:
        super()._describe(description)
        self._attr_name = f"{description.name} Minimum"


class MaximumSensor(MinMaxSensor):
    """The channel's highest reading since it was last reset."""

    suffix = "maximum"

    _attr_translation_key = "maximum"

    @classmethod
    def _value(cls, channel: ThermoworksChannel) -> float | None:
        return channel.maximum

    def _describe(self, description: MinMaxDescription) -> None:
        super()._describe(description)
        self._attr_name = f"{description.name} Maximum"


# Every sensor type. Each is created for the sources on a device that have it.
SENSORS: list[type[DeviceSensor[Any] | FanSensor[Any, Any] | ChannelSensor[Any, Any]]] = [
    BatterySensor,
    SignalSensor,
    LastSeenSensor,
    TransmitIntervalSensor,
    FanStateSensor,
    FanSetTemperatureSensor,
    HumiditySensor,
    TemperatureSensor,
    HighAlarmThresholdSensor,
    LowAlarmThresholdSensor,
    MinimumSensor,
    MaximumSensor,
]
