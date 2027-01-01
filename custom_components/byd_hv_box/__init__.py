"""BYD HV BOX Component"""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_CELL_VOLTAGES, DOMAIN
from .sensor import BydCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a BYD Battery-Box HV from a config entry."""
    coordinators = hass.data.get(DOMAIN, {})
    coordinator = coordinators.get(entry.entry_id)
    if coordinator is None:
        cell_voltages = entry.options.get(
            CONF_CELL_VOLTAGES, entry.data.get(CONF_CELL_VOLTAGES, False)
        )
        coordinator = BydCoordinator(
            hass,
            entry.data[CONF_HOST],
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            config_entry=entry,
            cell_voltages=cell_voltages,
        )
        # HA retries this config entry if the battery is not reachable yet.
        await coordinator.async_config_entry_first_refresh()
        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
