"""Button platform for ChirpStack device actions (Phase 3)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up ChirpStack button entities for all configured tenant subentries."""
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
            new_entities: list[ButtonEntity] = []
            for dev_eui in coord.data.devices:
                if dev_eui in known:
                    continue
                known.add(dev_eui)
                new_entities.append(ChirpStackFlushQueueButton(coord, dev_eui))
            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackFlushQueueButton(ChirpStackDeviceEntity, ButtonEntity):
    """Button to flush all pending downlinks for a ChirpStack LoRaWAN device."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "flush_queue"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_flush_queue"

    async def async_press(self) -> None:
        """Flush the device's downlink queue on ChirpStack."""
        try:
            await self.coordinator.client.flush_queue(
                self._dev_eui, self.coordinator.api_key
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to flush downlink queue for {self._dev_eui}: {err}"
            ) from err
