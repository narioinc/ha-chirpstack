"""Device tracker platform for GPS LoRaWAN devices (Phase 2) and Gateways (Phase 4)."""

from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ChirpStackTenantCoordinator
from .entity import ChirpStackDeviceEntity, ChirpStackGatewayEntity
from .models import HubRuntimeData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack device_tracker entities for GPS devices and gateways."""
    runtime_data = entry.runtime_data

    for subentry_id, coordinator in runtime_data.coordinators.items():
        known_dev_trackers: set[str] = set()
        known_gw_trackers: set[str] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known_devs: set[str] = known_dev_trackers,
            known_gws: set[str] = known_gw_trackers,
        ) -> None:
            if not coord.data:
                return
            new_entities: list[TrackerEntity] = []

            for dev_eui, tel in coord.data.telemetry.items():
                if dev_eui in known_devs or dev_eui not in coord.data.devices:
                    continue
                if tel.latitude is not None and tel.longitude is not None:
                    known_devs.add(dev_eui)
                    new_entities.append(ChirpStackDeviceTracker(coord, dev_eui))

            for gw_id, gw in coord.data.gateways.items():
                if gw_id in known_gws:
                    continue
                if gw.latitude is not None and gw.longitude is not None:
                    known_gws.add(gw_id)
                    new_entities.append(ChirpStackGatewayTracker(coord, gw_id))

            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackDeviceTracker(ChirpStackDeviceEntity, TrackerEntity):
    """GPS tracker for a LoRaWAN device reporting latitude/longitude in uplinks."""

    _attr_translation_key = "location"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_location"

    @property
    def source_type(self) -> SourceType:
        """Return GPS source type."""
        return SourceType.GPS

    @property
    def latitude(self) -> float | None:
        """Return last reported latitude."""
        tel = self.telemetry
        return tel.latitude if tel else None

    @property
    def longitude(self) -> float | None:
        """Return last reported longitude."""
        tel = self.telemetry
        return tel.longitude if tel else None

    @property
    def battery_level(self) -> int | None:
        """Return device battery level if available."""
        dev = self.device
        if dev and dev.battery_level is not None:
            return int(round(dev.battery_level))
        return None


class ChirpStackGatewayTracker(ChirpStackGatewayEntity, TrackerEntity):
    """Location tracker for a ChirpStack LoRaWAN Gateway."""

    _attr_translation_key = "gateway_location"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator, gateway_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_gw_{gateway_id}_location"

    @property
    def source_type(self) -> SourceType:
        """Return GPS source type."""
        return SourceType.GPS

    @property
    def latitude(self) -> float | None:
        """Return gateway latitude."""
        gw = self.gateway
        return gw.latitude if gw else None

    @property
    def longitude(self) -> float | None:
        """Return gateway longitude."""
        gw = self.gateway
        return gw.longitude if gw else None
