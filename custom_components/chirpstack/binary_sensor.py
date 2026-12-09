"""Binary sensor platform for the ChirpStack integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ChirpStackTenantCoordinator
from .entity import ChirpStackDeviceEntity
from .models import HubRuntimeData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack binary sensors for all configured tenant subentries."""
    runtime_data = entry.runtime_data

    for subentry_id, coordinator in runtime_data.coordinators.items():
        known_dev_euis: set[str] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known: set[str] = known_dev_euis,
        ) -> None:
            if not coord.data:
                return
            new_entities: list[BinarySensorEntity] = []
            for dev_eui in coord.data.devices:
                if dev_eui in known:
                    continue
                known.add(dev_eui)
                new_entities.append(ChirpStackConnectivityBinarySensor(coord, dev_eui))
                new_entities.append(ChirpStackExternalPowerBinarySensor(coord, dev_eui))
            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackConnectivityBinarySensor(ChirpStackDeviceEntity, BinarySensorEntity):
    """Binary sensor indicating whether a LoRaWAN device is online or offline."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "connectivity"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_connectivity"

    @property
    def is_on(self) -> bool | None:
        """Return True if device is online, False if offline or never seen."""
        dev = self.device
        if dev is None:
            return None
        return self.coordinator.is_device_online(dev)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose ChirpStack metadata as state attributes."""
        dev = self.device
        if dev is None:
            return {}
        return {
            "dev_eui": dev.dev_eui,
            "application_id": dev.application_id,
            "application_name": dev.application_name,
            "tenant_id": dev.tenant_id,
            "tenant_name": dev.tenant_name,
            "device_profile_id": dev.device_profile_id,
            "device_profile_name": dev.device_profile_name,
            "description": dev.description,
            "tags": dev.tags,
        }


class ChirpStackExternalPowerBinarySensor(ChirpStackDeviceEntity, BinarySensorEntity):
    """Diagnostic binary sensor indicating external power source status."""

    _attr_device_class = BinarySensorDeviceClass.POWER
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "external_power"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_external_power"

    @property
    def is_on(self) -> bool | None:
        """Return True if externally powered, False if battery, None if unknown."""
        dev = self.device
        if dev is None or not dev.has_device_status:
            return None
        return dev.external_power_source
