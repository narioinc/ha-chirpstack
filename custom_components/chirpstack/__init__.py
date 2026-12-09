"""The ChirpStack integration for Home Assistant."""

from __future__ import annotations

import logging

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType

from .api import ChirpStackClient
from .const import (
    CONF_HOST,
    CONF_HUB_NAME,
    CONF_PORT,
    CONF_USE_TLS,
    CONF_VERIFY_SSL,
    CONF_WEBHOOK_ID,
    DEFAULT_PORT,
    DEFAULT_USE_TLS,
    DEFAULT_VERIFY_SSL,
    PLATFORMS,
    SUBENTRY_TYPE_TENANT,
)
from .coordinator import ChirpStackTenantCoordinator, hub_device_identifier
from .models import HubRuntimeData
from .services import async_register_services, async_unregister_services_if_unused
from .telemetry import (
    async_register_hub_webhook,
    async_subscribe_hub_mqtt,
    async_unregister_hub_webhook,
)

_LOGGER = logging.getLogger(__name__)

type ChirpStackConfigEntry = ConfigEntry[HubRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: ChirpStackConfigEntry) -> bool:
    """Set up a ChirpStack Server Hub from a config entry."""
    client = ChirpStackClient(
        host=entry.data[CONF_HOST],
        port=int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        use_tls=bool(entry.data.get(CONF_USE_TLS, DEFAULT_USE_TLS)),
        verify_ssl=bool(entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)),
    )

    # Ensure every hub has a persistent webhook_id for ChirpStack HTTP integration (Phase 2)
    webhook_id = entry.data.get(CONF_WEBHOOK_ID)
    if not webhook_id:
        webhook_id = webhook.async_generate_id()
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_WEBHOOK_ID: webhook_id},
        )

    # Always register the Hub device immediately even if 0 tenants are configured yet
    dev_reg = dr.async_get(hass)
    dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={hub_device_identifier(entry.entry_id)},
        name=entry.data.get(CONF_HUB_NAME) or entry.title,
        manufacturer="ChirpStack",
        model="ChirpStack v4 Server",
        entry_type=DeviceEntryType.SERVICE,
    )

    coordinators: dict[str, ChirpStackTenantCoordinator] = {}
    for subentry_id, subentry in entry.subentries.items():
        if subentry.subentry_type != SUBENTRY_TYPE_TENANT:
            continue
        coordinator = ChirpStackTenantCoordinator(
            hass=hass,
            config_entry=entry,
            subentry=subentry,
            client=client,
        )
        await coordinator.async_load_persisted_telemetry()
        await coordinator.async_config_entry_first_refresh()
        coordinators[subentry_id] = coordinator

    entry.runtime_data = HubRuntimeData(
        client=client,
        coordinators=coordinators,
        webhook_id=webhook_id,
    )

    # Phase 2: Register HTTP webhook & optional MQTT subscription
    await async_register_hub_webhook(hass, entry, webhook_id)
    entry.runtime_data.mqtt_unsub = await async_subscribe_hub_mqtt(hass, entry)

    # Phase 3: Register downlink services
    await async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: ChirpStackConfigEntry
) -> None:
    """Reload the hub when options or subentries change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: ChirpStackConfigEntry
) -> bool:
    """Unload a ChirpStack Server Hub config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and entry.runtime_data:
        async_unregister_hub_webhook(hass, entry.runtime_data.webhook_id)
        if entry.runtime_data.mqtt_unsub:
            entry.runtime_data.mqtt_unsub()
        await entry.runtime_data.client.async_close()
        entry.runtime_data = None  # type: ignore[assignment]
        async_unregister_services_if_unused(hass)
    return unload_ok
