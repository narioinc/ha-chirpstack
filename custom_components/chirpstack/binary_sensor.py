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
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.device_registry import DeviceInfo as HADeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_HUB_NAME, CONF_IGNORED_PAYLOAD_KEYS
from .coordinator import ChirpStackTenantCoordinator, hub_device_identifier
from .entity import ChirpStackDeviceEntity, ChirpStackGatewayEntity
from .models import HubRuntimeData

_BINARY_DEVICE_CLASS_HINTS: tuple[tuple[tuple[str, ...], BinarySensorDeviceClass], ...] = (
    (("motion", "pir"), BinarySensorDeviceClass.MOTION),
    (("occupancy", "presence"), BinarySensorDeviceClass.OCCUPANCY),
    (("door", "contact", "magnet"), BinarySensorDeviceClass.DOOR),
    (("window",), BinarySensorDeviceClass.WINDOW),
    (("open",), BinarySensorDeviceClass.OPENING),
    (("leak", "water", "moisture", "flood"), BinarySensorDeviceClass.MOISTURE),
    (("smoke",), BinarySensorDeviceClass.SMOKE),
    (("gas",), BinarySensorDeviceClass.GAS),
    (("tamper",), BinarySensorDeviceClass.TAMPER),
    (("vibration", "tilt"), BinarySensorDeviceClass.VIBRATION),
    (("alarm", "alert"), BinarySensorDeviceClass.PROBLEM),
)


def _infer_binary_device_class(key: str) -> BinarySensorDeviceClass | None:
    """Infer a BinarySensorDeviceClass from a decoded payload key name."""
    lower = key.lower()
    for keywords, device_class in _BINARY_DEVICE_CLASS_HINTS:
        if any(word in lower for word in keywords):
            return device_class
    return None


def _parse_ignored_keys(raw: str | None) -> set[str]:
    """Parse comma-separated ignored decoded payload keys."""
    if not raw:
        return set()
    return {k.strip().lower() for k in raw.split(",") if k.strip()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack binary sensors for the hub and all tenant subentries."""
    runtime_data = entry.runtime_data
    ignored_keys = _parse_ignored_keys(entry.options.get(CONF_IGNORED_PAYLOAD_KEYS))

    # Hub-level server connectivity binary sensor
    async_add_entities([ChirpStackHubConnectivityBinarySensor(entry)])

    for subentry_id, coordinator in runtime_data.coordinators.items():
        known_dev_euis: set[str] = set()
        known_gw_ids: set[str] = set()
        known_decoded_bools: set[tuple[str, str]] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known_devs: set[str] = known_dev_euis,
            known_gws: set[str] = known_gw_ids,
            known_bools: set[tuple[str, str]] = known_decoded_bools,
            ignored: set[str] = ignored_keys,
        ) -> None:
            if not coord.data:
                return
            new_entities: list[BinarySensorEntity] = []

            for dev_eui in coord.data.devices:
                if dev_eui not in known_devs:
                    known_devs.add(dev_eui)
                    new_entities.append(ChirpStackConnectivityBinarySensor(coord, dev_eui))
                    new_entities.append(ChirpStackExternalPowerBinarySensor(coord, dev_eui))

            # Phase 2: Dynamic boolean decoded payload binary sensors
            for dev_eui, tel in coord.data.telemetry.items():
                if dev_eui not in coord.data.devices:
                    continue
                for key, val in tel.decoded_values.items():
                    if key.lower() in ignored:
                        continue
                    if isinstance(val, bool) and (dev_eui, key) not in known_bools:
                        known_bools.add((dev_eui, key))
                        new_entities.append(
                            ChirpStackDecodedBinarySensor(coord, dev_eui, key)
                        )

            # Phase 4: Gateway connectivity binary sensors
            for gw_id in coord.data.gateways:
                if gw_id not in known_gws:
                    known_gws.add(gw_id)
                    new_entities.append(
                        ChirpStackGatewayConnectivityBinarySensor(coord, gw_id)
                    )

            if new_entities:
                async_add_entities(new_entities, config_subentry_id=sub_id)

        _async_sync_entities()
        entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))


class ChirpStackHubConnectivityBinarySensor(BinarySensorEntity):
    """Connectivity sensor for the ChirpStack Server Hub itself."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "hub_connectivity"

    def __init__(self, entry: ConfigEntry[HubRuntimeData]) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_hub_connectivity"
        self._attr_device_info = HADeviceInfo(
            identifiers={hub_device_identifier(entry.entry_id)},
            name=entry.data.get(CONF_HUB_NAME) or entry.title,
            manufacturer="ChirpStack",
            model="ChirpStack v4 Server",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Listen to all tenant coordinators on this hub."""
        await super().async_added_to_hass()
        for coord in self._entry.runtime_data.coordinators.values():
            self.async_on_remove(coord.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        """Return True if the ChirpStack server is reachable for at least one tenant."""
        coords = list(self._entry.runtime_data.coordinators.values())
        if not coords:
            return True
        return any(c.last_update_success for c in coords)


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


class ChirpStackDecodedBinarySensor(ChirpStackDeviceEntity, BinarySensorEntity):
    """Dynamic binary sensor created from boolean fields in ChirpStack uplink `object`."""

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
        payload_key: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        self._payload_key = payload_key
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_payload_{payload_key}"
        self._attr_name = payload_key.replace("_", " ").strip().title()
        self._attr_device_class = _infer_binary_device_class(payload_key)

    @property
    def is_on(self) -> bool | None:
        """Return the latest boolean value for this decoded payload key."""
        tel = self.telemetry
        if tel is None:
            return None
        val = tel.decoded_values.get(self._payload_key)
        return bool(val) if isinstance(val, bool) else None


class ChirpStackGatewayConnectivityBinarySensor(
    ChirpStackGatewayEntity, BinarySensorEntity
):
    """Binary sensor indicating whether a ChirpStack LoRaWAN Gateway is online."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "gateway_connectivity"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator, gateway_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_gw_{gateway_id}_connectivity"

    @property
    def is_on(self) -> bool | None:
        """Return True if gateway state is ONLINE."""
        gw = self.gateway
        if gw is None:
            return None
        return self.coordinator.is_gateway_online(gw)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose gateway metadata as state attributes."""
        gw = self.gateway
        if gw is None:
            return {}
        return {
            "gateway_id": gw.gateway_id,
            "tenant_id": gw.tenant_id,
            "tenant_name": gw.tenant_name,
            "state": gw.state,
            "description": gw.description,
            "latitude": gw.latitude,
            "longitude": gw.longitude,
            "altitude": gw.altitude,
            "properties": gw.properties,
        }
