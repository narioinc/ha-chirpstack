"""Sensor platform for the ChirpStack integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ChirpStackTenantCoordinator
from .entity import (
    ChirpStackApplicationEntity,
    ChirpStackDeviceEntity,
    ChirpStackTenantEntity,
)
from .models import HubRuntimeData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack sensors for all configured tenant subentries."""
    runtime_data = entry.runtime_data

    for subentry_id, coordinator in runtime_data.coordinators.items():
        # Tenant-level diagnostic summary sensors
        async_add_entities(
            [
                ChirpStackTenantApplicationsCountSensor(coordinator),
                ChirpStackTenantDevicesCountSensor(coordinator),
            ],
            config_subentry_id=subentry_id,
        )

        known_app_ids: set[str] = set()
        known_dev_euis: set[str] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known_apps: set[str] = known_app_ids,
            known_devs: set[str] = known_dev_euis,
        ) -> None:
            if not coord.data:
                return
            new_entities: list[SensorEntity] = []

            for app_id in coord.data.applications:
                if app_id in known_apps:
                    continue
                known_apps.add(app_id)
                new_entities.append(ChirpStackAppDevicesCountSensor(coord, app_id))

            for dev_eui in coord.data.devices:
                if dev_eui in known_devs:
                    continue
                known_devs.add(dev_eui)
                new_entities.append(ChirpStackLastSeenSensor(coord, dev_eui))
                new_entities.append(ChirpStackBatterySensor(coord, dev_eui))
                new_entities.append(ChirpStackLinkMarginSensor(coord, dev_eui))

            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackTenantApplicationsCountSensor(ChirpStackTenantEntity, SensorEntity):
    """Diagnostic sensor showing the number of applications in a tenant."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "tenant_applications"

    def __init__(self, coordinator: ChirpStackTenantCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{coordinator.tenant_id}_applications_count"

    @property
    def native_value(self) -> int | None:
        """Return the number of applications in this tenant."""
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data.applications)


class ChirpStackTenantDevicesCountSensor(ChirpStackTenantEntity, SensorEntity):
    """Diagnostic sensor showing total, online, and offline devices in a tenant."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "tenant_devices"

    def __init__(self, coordinator: ChirpStackTenantCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{coordinator.tenant_id}_devices_count"

    @property
    def native_value(self) -> int | None:
        """Return total number of devices in this tenant."""
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data.devices)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return online and offline counts."""
        if not self.coordinator.data:
            return {}
        devices = self.coordinator.data.devices.values()
        online = sum(1 for dev in devices if self.coordinator.is_device_online(dev))
        total = len(self.coordinator.data.devices)
        return {
            "tenant_id": self.coordinator.tenant_id,
            "online_count": online,
            "offline_count": total - online,
        }


class ChirpStackAppDevicesCountSensor(ChirpStackApplicationEntity, SensorEntity):
    """Diagnostic sensor showing total, online, and offline devices in an app."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "app_devices"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        application_id: str,
    ) -> None:
        super().__init__(coordinator, application_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{application_id}_devices_count"

    @property
    def native_value(self) -> int | None:
        """Return total number of devices in this application."""
        if not self.coordinator.data:
            return None
        return sum(
            1
            for dev in self.coordinator.data.devices.values()
            if dev.application_id == self._application_id
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return online and offline counts for this application."""
        if not self.coordinator.data:
            return {}
        app_devices = [
            dev
            for dev in self.coordinator.data.devices.values()
            if dev.application_id == self._application_id
        ]
        online = sum(1 for dev in app_devices if self.coordinator.is_device_online(dev))
        return {
            "application_id": self._application_id,
            "online_count": online,
            "offline_count": len(app_devices) - online,
        }


class ChirpStackLastSeenSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic timestamp sensor for when a LoRaWAN device was last seen."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_seen"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_last_seen"

    @property
    def native_value(self) -> datetime | None:
        """Return the UTC timestamp of the last uplink/packet, or None if never seen."""
        dev = self.device
        return dev.last_seen_at if dev else None


class ChirpStackBatterySensor(ChirpStackDeviceEntity, SensorEntity):
    """Battery percentage sensor from ChirpStack device status."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "battery"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_battery"

    @property
    def native_value(self) -> float | None:
        """Return battery percentage if available, else None."""
        dev = self.device
        if dev is None or not dev.has_device_status:
            return None
        return dev.battery_level


class ChirpStackLinkMarginSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic sensor reporting the device's demodulation SNR margin in dB."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "link_margin"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_link_margin"

    @property
    def native_value(self) -> int | None:
        """Return the link margin in dB if available."""
        dev = self.device
        if dev is None or not dev.has_device_status:
            return None
        return dev.margin
