"""Event platform for ChirpStack LoRaWAN devices."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ChirpStackTenantCoordinator
from .entity import ChirpStackDeviceEntity
from .models import HubRuntimeData

_EVENT_TYPE_MAP: dict[str, str] = {
    "up": "uplink",
    "join": "join",
    "status": "status",
    "ack": "ack",
    "txack": "txack",
    "log": "log",
    "location": "location",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack event entities for all configured tenant subentries."""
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
            new_entities: list[EventEntity] = []
            for dev_eui in coord.data.devices:
                if dev_eui in known:
                    continue
                known.add(dev_eui)
                new_entities.append(ChirpStackDeviceEventEntity(coord, dev_eui))
            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackDeviceEventEntity(ChirpStackDeviceEntity, EventEntity):
    """Native Home Assistant EventEntity for LoRaWAN device events."""

    _attr_translation_key = "device_event"
    _attr_event_types = list(_EVENT_TYPE_MAP.values())

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_event"

    async def async_added_to_hass(self) -> None:
        """Subscribe to real-time ChirpStack events for this device."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_device_event_listener(
                self._dev_eui, self._handle_device_event
            )
        )

    @callback
    def _handle_device_event(self, raw_event_type: str, payload: dict[str, Any]) -> None:
        """Trigger the HA EventEntity with structured attributes."""
        mapped = _EVENT_TYPE_MAP.get(raw_event_type)
        if not mapped:
            return

        attrs: dict[str, Any] = {"dev_eui": self._dev_eui}
        if raw_event_type == "up":
            if payload.get("fCnt") is not None:
                attrs["f_cnt"] = payload["fCnt"]
            if payload.get("fPort") is not None:
                attrs["f_port"] = payload["fPort"]
            decoded = payload.get("object")
            if isinstance(decoded, dict):
                attrs["object"] = decoded
                if isinstance(decoded.get("event"), str):
                    attrs["decoded_event"] = decoded["event"]
        elif raw_event_type == "join" and payload.get("devAddr"):
            attrs["dev_addr"] = payload["devAddr"]
        elif raw_event_type == "status":
            if payload.get("margin") is not None:
                attrs["margin"] = payload["margin"]
            if payload.get("batteryLevel") is not None:
                attrs["battery_level"] = payload["batteryLevel"]

        self._trigger_event(mapped, attrs)
        self.async_write_ha_state()
