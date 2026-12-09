"""Base entity classes for the ChirpStack integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.device_registry import DeviceInfo as HADeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import (
    ChirpStackTenantCoordinator,
    app_device_identifier,
    gateway_device_identifier,
    hub_device_identifier,
    lorawan_device_identifier,
    tenant_device_identifier,
)
from .models import ApplicationInfo, DeviceInfo, DeviceTelemetry, GatewayInfo


class ChirpStackTenantEntity(CoordinatorEntity[ChirpStackTenantCoordinator]):
    """Base entity attached to a ChirpStack Tenant service device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ChirpStackTenantCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_device_info = HADeviceInfo(
            identifiers={tenant_device_identifier(entry_id, coordinator.tenant_id)},
            name=f"Tenant: {coordinator.tenant_name}",
            manufacturer="ChirpStack",
            model="Tenant",
            entry_type=DeviceEntryType.SERVICE,
            via_device=hub_device_identifier(entry_id),
        )


class ChirpStackApplicationEntity(CoordinatorEntity[ChirpStackTenantCoordinator]):
    """Base entity attached to a ChirpStack Application service device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        application_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._application_id = application_id
        entry_id = coordinator.config_entry.entry_id
        app = self.application
        app_name = app.name if app else application_id
        self._attr_device_info = HADeviceInfo(
            identifiers={app_device_identifier(entry_id, application_id)},
            name=f"App: {app_name}",
            manufacturer="ChirpStack",
            model="Application",
            entry_type=DeviceEntryType.SERVICE,
            via_device=tenant_device_identifier(entry_id, coordinator.tenant_id),
        )

    @property
    def application(self) -> ApplicationInfo | None:
        """Return the current application info from coordinator data."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.applications.get(self._application_id)

    @property
    def available(self) -> bool:
        """Entity is available while the coordinator is healthy and app exists."""
        return super().available and self.application is not None


class ChirpStackDeviceEntity(CoordinatorEntity[ChirpStackTenantCoordinator]):
    """Base entity attached to a ChirpStack LoRaWAN device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator)
        self._dev_eui = dev_eui
        entry_id = coordinator.config_entry.entry_id
        dev = self.device
        self._attr_device_info = HADeviceInfo(
            identifiers={lorawan_device_identifier(entry_id, dev_eui)},
            name=dev.name if dev else dev_eui,
            manufacturer="ChirpStack",
            model=(
                dev.device_profile_name
                if dev and dev.device_profile_name
                else "LoRaWAN Device"
            ),
            serial_number=dev_eui,
            via_device=(
                app_device_identifier(entry_id, dev.application_id)
                if dev
                else tenant_device_identifier(entry_id, coordinator.tenant_id)
            ),
        )

    @property
    def device(self) -> DeviceInfo | None:
        """Return the latest DeviceInfo for this DevEUI."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.devices.get(self._dev_eui)

    @property
    def telemetry(self) -> DeviceTelemetry | None:
        """Return the latest real-time telemetry for this DevEUI."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.telemetry.get(self._dev_eui)

    @property
    def available(self) -> bool:
        """Entity stays available even when the LoRaWAN device is offline."""
        return super().available and self.device is not None


class ChirpStackGatewayEntity(CoordinatorEntity[ChirpStackTenantCoordinator]):
    """Base entity attached to a ChirpStack LoRaWAN Gateway (Phase 4)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._gateway_id = gateway_id
        entry_id = coordinator.config_entry.entry_id
        gw = self.gateway
        self._attr_device_info = HADeviceInfo(
            identifiers={gateway_device_identifier(entry_id, gateway_id)},
            name=gw.name if gw else gateway_id,
            manufacturer="ChirpStack",
            model="LoRaWAN Gateway",
            serial_number=gateway_id,
            via_device=tenant_device_identifier(entry_id, coordinator.tenant_id),
        )

    @property
    def gateway(self) -> GatewayInfo | None:
        """Return the latest GatewayInfo for this gateway ID."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.gateways.get(self._gateway_id)

    @property
    def available(self) -> bool:
        """Entity stays available even when the gateway is offline."""
        return super().available and self.gateway is not None
