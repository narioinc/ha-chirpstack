"""Button platform for ChirpStack device actions and downlink presets."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import ChirpStackError
from .const import CONF_DOWNLINK_PRESETS
from .coordinator import ChirpStackTenantCoordinator
from .entity import ChirpStackDeviceEntity
from .models import HubRuntimeData

_LOGGER = logging.getLogger(__name__)


def parse_downlink_presets(raw: str | None) -> list[tuple[str, int, bytes]]:
    """Parse 'Name:f_port:payload_hex' entries separated by commas or newlines."""
    if not raw:
        return []
    presets: list[tuple[str, int, bytes]] = []
    for chunk in raw.replace("\n", ",").split(","):
        item = chunk.strip()
        if not item:
            continue
        parts = [p.strip() for p in item.split(":")]
        if len(parts) != 3:
            _LOGGER.warning("Ignoring invalid ChirpStack downlink preset '%s'", item)
            continue
        name, raw_port, raw_hex = parts
        try:
            f_port = int(raw_port)
            if not (1 <= f_port <= 223):
                raise ValueError("f_port out of range")
            payload = bytes.fromhex(raw_hex.replace(" ", "").removeprefix("0x"))
        except ValueError:
            _LOGGER.warning("Ignoring invalid ChirpStack downlink preset '%s'", item)
            continue
        if name:
            presets.append((name, f_port, payload))
    return presets


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack button entities for all configured tenant subentries."""
    runtime_data = entry.runtime_data
    presets = parse_downlink_presets(entry.options.get(CONF_DOWNLINK_PRESETS))

    for subentry_id, coordinator in runtime_data.coordinators.items():
        known_dev_euis: set[str] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known: set[str] = known_dev_euis,
            hub_presets: list[tuple[str, int, bytes]] = presets,
        ) -> None:
            if not coord.data:
                return
            new_entities: list[ButtonEntity] = []
            for dev_eui in coord.data.devices:
                if dev_eui in known:
                    continue
                known.add(dev_eui)
                new_entities.append(ChirpStackFlushQueueButton(coord, dev_eui))
                for preset_name, f_port, payload in hub_presets:
                    new_entities.append(
                        ChirpStackDownlinkPresetButton(
                            coord, dev_eui, preset_name, f_port, payload
                        )
                    )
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


class ChirpStackDownlinkPresetButton(ChirpStackDeviceEntity, ButtonEntity):
    """User-configured preset button that enqueues a fixed downlink frame."""

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
        preset_name: str,
        f_port: int,
        payload: bytes,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        self._f_port = f_port
        self._payload = payload
        slug = preset_name.lower().replace(" ", "_")
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_preset_{slug}"
        self._attr_name = preset_name

    async def async_press(self) -> None:
        """Enqueue the preset downlink frame on ChirpStack."""
        try:
            await self.coordinator.client.enqueue_downlink(
                dev_eui=self._dev_eui,
                f_port=self._f_port,
                api_key=self.coordinator.api_key,
                data=self._payload,
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to enqueue preset downlink for {self._dev_eui}: {err}"
            ) from err
