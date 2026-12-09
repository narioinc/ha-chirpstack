"""Switch platform for enabling/disabling ChirpStack LoRaWAN devices."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import ChirpStackError
from .coordinator import ChirpStackTenantCoordinator
from .entity import ChirpStackDeviceEntity
from .models import HubRuntimeData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack device enabled switches for all tenant subentries."""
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
            new_entities: list[SwitchEntity] = []
            for dev_eui in coord.data.devices:
                if dev_eui in known:
                    continue
                known.add(dev_eui)
                new_entities.append(ChirpStackDeviceEnabledSwitch(coord, dev_eui))
            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackDeviceEnabledSwitch(ChirpStackDeviceEntity, SwitchEntity):
    """Switch to enable or disable a LoRaWAN device in ChirpStack."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "device_enabled"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_enabled"

    @property
    def is_on(self) -> bool | None:
        """Return True when the device is enabled in ChirpStack."""
        if not self.coordinator.data:
            return None
        disabled = self.coordinator.data.disabled_devices.get(self._dev_eui)
        if disabled is None:
            return True
        return not disabled

    async def _async_set_enabled(self, enabled: bool) -> None:
        try:
            await self.coordinator.client.set_device_disabled(
                self._dev_eui,
                is_disabled=not enabled,
                api_key=self.coordinator.api_key,
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to update enabled state for {self._dev_eui}: {err}"
            ) from err

        if self.coordinator.data:
            self.coordinator.data.disabled_devices[self._dev_eui] = not enabled
            self.coordinator.async_set_updated_data(self.coordinator.data)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the device in ChirpStack."""
        await self._async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the device in ChirpStack."""
        await self._async_set_enabled(False)
