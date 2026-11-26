"""The Thermoworks Cloud integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntry

from .budget import RequestBudget
from .const import DOMAIN
from .coordinator import ThermoworksCoordinator

# The list of platforms provided by this integration
PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SENSOR]

MANUFACTURER = "ThermoWorks"


@dataclass
class RuntimeData:
    """Data available globally throughout the integration."""

    coordinator: ThermoworksCoordinator
    cancel_update_listener: Callable


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Thermoworks Cloud from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # Initialise the coordinator that manages data updates from your api.
    # This is defined in coordinator.py
    coordinator = ThermoworksCoordinator(hass, entry)

    # Perform an initial data load from api.
    # async_config_entry_first_refresh() is special in that it does not log errors if it fails
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        # Setup is retried with a new coordinator, which continues from the saved count
        if coordinator.budget is not None:
            await coordinator.budget.async_unload()
        raise

    # Register devices now, so they exist with their details before entities attach to
    # them, then again after every refresh to keep the details current
    _async_register_devices(hass, entry, coordinator)
    entry.async_on_unload(
        coordinator.async_add_listener(
            lambda: _async_register_devices(hass, entry, coordinator)
        )
    )

    # Initialise a listener for config flow options changes.
    # See config_flow for defining an options setting that shows up as configure on the integration.
    cancel_update_listener = entry.add_update_listener(_async_update_listener)

    # Add the coordinator and update listener to hass data to make
    # accessible throughout your integration
    # Note: this will change on HA2024.6 to save on the config entry.
    hass.data[DOMAIN][entry.entry_id] = RuntimeData(
        coordinator, cancel_update_listener)

    # Setup platforms (based on the list of entity types in PLATFORMS defined above)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Return true to denote a successful setup.
    return True


@callback
def _async_register_devices(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: ThermoworksCoordinator
) -> None:
    """Register each ThermoWorks device, and each fan accessory, ahead of time.

    This is done here rather than relying on registration through entities' `device_info`
    property so that:
    - Device details (name, model, firmware) are defined once regardless of entity
    - Details stay current, as this runs after every successful fetch

    Each device is registered using it's `ha_device_identifier` which is created when the 
    device is parsed. The `ha_device_identifier` is also how entities to attach to the device.
    """
    # A failed refresh keeps the previous data, which was already registered
    if not coordinator.last_update_success:
        return

    registry = dr.async_get(hass)
    # async_get_or_create creates a device the first time, then only writes when a detail changed
    for device in coordinator.data.devices.values():
        gateway_entry = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, device.ha_device_identifier)},
            name=device.label,
            manufacturer=MANUFACTURER,
            model=device.device_name,
            sw_version=device.firmware,
            serial_number=device.serial,
        )
        if device.fan is not None:
            # After its gateway, which the fan is connected through
            registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={(DOMAIN, device.fan.ha_device_identifier)},
                name=device.fan.name,
                manufacturer=MANUFACTURER,
                via_device_id=gateway_entry.id,
            )


async def _async_update_listener(hass: HomeAssistant, config_entry):
    """Handle config options update."""
    # Reload the integration when the options change.
    await hass.config_entries.async_reload(config_entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Delete device if selected from UI."""
    # Adding this function shows the delete device option in the UI.
    # Remove this function if you do not want that option.
    # You may need to do some checks here before allowing devices to be removed.
    return True


async def async_unload_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Unload a config entry.

    This is called when you remove your integration or shutdown HA.
    If you have created any custom services, they need to be removed here too.
    """

    # Remove the config options update listener
    hass.data[DOMAIN][config_entry.entry_id].cancel_update_listener()

    # Save the request count now, so the next setup of this entry continues from it
    if (budget := hass.data[DOMAIN][config_entry.entry_id].coordinator.budget) is not None:
        await budget.async_unload()

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(
        config_entry, PLATFORMS
    )

    # Remove the config entry from the hass data object.
    if unload_ok:
        hass.data[DOMAIN].pop(config_entry.entry_id)

    # Return that unloading was successful.
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the saved request count of a deleted config entry."""
    await RequestBudget(hass, entry).async_remove()
