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
from homeassistant.const import (
    CONCENTRATION_PARTS_PER_MILLION,
    LIGHT_LUX,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfLength,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_IGNORED_PAYLOAD_KEYS, CONF_PAYLOAD_UNIT_OVERRIDES
from .coordinator import ChirpStackTenantCoordinator
from .entity import (
    ChirpStackApplicationEntity,
    ChirpStackDeviceEntity,
    ChirpStackGatewayEntity,
    ChirpStackTenantEntity,
)
from .models import HubRuntimeData

_SENSOR_HINTS: tuple[
    tuple[tuple[str, ...], SensorDeviceClass | None, str | None], ...
] = (
    # Check voltage (incl. battery_v / battery_mv) BEFORE battery percentage
    (("millivolt",), SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.MILLIVOLT),
    (("voltage", "vdd", "vbat", "volt"), SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT),
    (("temperature", "temp"), SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    (("humidity", "hum", "rh"), SensorDeviceClass.HUMIDITY, PERCENTAGE),
    (("pressure", "barometer"), SensorDeviceClass.PRESSURE, UnitOfPressure.HPA),
    (("current", "amp"), SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE),
    (("power", "watt"), SensorDeviceClass.POWER, UnitOfPower.WATT),
    (("energy", "kwh"), SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR),
    (("co2",), SensorDeviceClass.CO2, CONCENTRATION_PARTS_PER_MILLION),
    (("illuminance", "lux", "light"), SensorDeviceClass.ILLUMINANCE, LIGHT_LUX),
    (("battery", "batt"), SensorDeviceClass.BATTERY, PERCENTAGE),
    (("distance", "level", "depth"), SensorDeviceClass.DISTANCE, UnitOfLength.METERS),
)

_SUFFIX_HINTS: tuple[
    tuple[tuple[str, ...], SensorDeviceClass | None, str | None], ...
] = (
    (("_mv",), SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.MILLIVOLT),
    (("_v",), SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT),
    (("_c", "_degc"), SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    (("_f", "_degf"), SensorDeviceClass.TEMPERATURE, UnitOfTemperature.FAHRENHEIT),
    (("_kpa",), SensorDeviceClass.PRESSURE, UnitOfPressure.KPA),
    (("_hpa",), SensorDeviceClass.PRESSURE, UnitOfPressure.HPA),
    (("_ppm",), SensorDeviceClass.CO2, CONCENTRATION_PARTS_PER_MILLION),
    (("_pct", "_percent"), SensorDeviceClass.BATTERY, PERCENTAGE),
)

_DIAGNOSTIC_PAYLOAD_KEYWORDS: tuple[str, ...] = (
    "protocol_version",
    "fw_version",
    "firmware",
    "event_code",
    "state_mask",
    "button_count",
    "frame_counter",
    "seq",
    "version",
)


def _is_diagnostic_payload_key(key: str) -> bool:
    """Return True if a decoded payload key looks like protocol metadata."""
    lower = key.lower()
    return any(word in lower for word in _DIAGNOSTIC_PAYLOAD_KEYWORDS)


def _infer_sensor_metadata(
    key: str, sample_value: Any
) -> tuple[SensorDeviceClass | None, str | None, SensorStateClass | None]:
    """Infer device_class, unit, and state_class from a decoded payload key."""
    if not isinstance(sample_value, (int, float)):
        return None, None, None

    lower = key.lower()

    # 1. Explicit unit suffixes take highest priority (e.g. battery_v -> V, battery_pct -> %)
    for suffixes, dev_class, unit in _SUFFIX_HINTS:
        if any(lower.endswith(sfx) for sfx in suffixes):
            if dev_class == SensorDeviceClass.BATTERY and "batt" not in lower:
                return None, PERCENTAGE, SensorStateClass.MEASUREMENT
            return dev_class, unit, SensorStateClass.MEASUREMENT

    # 2. Keyword matching
    for keywords, dev_class, unit in _SENSOR_HINTS:
        if any(word in lower for word in keywords):
            state_class = (
                SensorStateClass.TOTAL_INCREASING
                if dev_class == SensorDeviceClass.ENERGY
                else SensorStateClass.MEASUREMENT
            )
            return dev_class, unit, state_class

    return None, None, SensorStateClass.MEASUREMENT


def _parse_ignored_keys(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {k.strip().lower() for k in raw.split(",") if k.strip()}


def _parse_unit_overrides(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    overrides: dict[str, str] = {}
    for item in raw.replace("\n", ",").split(","):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        if k.strip() and v.strip():
            overrides[k.strip().lower()] = v.strip()
    return overrides


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ChirpStack sensors for all configured tenant subentries."""
    runtime_data = entry.runtime_data
    ignored_keys = _parse_ignored_keys(entry.options.get(CONF_IGNORED_PAYLOAD_KEYS))
    unit_overrides = _parse_unit_overrides(entry.options.get(CONF_PAYLOAD_UNIT_OVERRIDES))

    for subentry_id, coordinator in runtime_data.coordinators.items():
        # Tenant-level diagnostic summary sensors
        async_add_entities(
            [
                ChirpStackTenantApplicationsCountSensor(coordinator),
                ChirpStackTenantDevicesCountSensor(coordinator),
                ChirpStackTenantGatewaysCountSensor(coordinator),
            ],
            config_subentry_id=subentry_id,
        )

        known_app_ids: set[str] = set()
        known_dev_euis: set[str] = set()
        known_gw_ids: set[str] = set()
        known_decoded_keys: set[tuple[str, str]] = set()

        @callback
        def _async_sync_entities(
            coord: ChirpStackTenantCoordinator = coordinator,
            sub_id: str = subentry_id,
            known_apps: set[str] = known_app_ids,
            known_devs: set[str] = known_dev_euis,
            known_gws: set[str] = known_gw_ids,
            known_decoded: set[tuple[str, str]] = known_decoded_keys,
            ignored: set[str] = ignored_keys,
            overrides: dict[str, str] = unit_overrides,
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
                # RF uplink & health diagnostic sensors
                new_entities.append(ChirpStackRssiSensor(coord, dev_eui))
                new_entities.append(ChirpStackSnrSensor(coord, dev_eui))
                new_entities.append(ChirpStackFrameCounterSensor(coord, dev_eui))
                new_entities.append(ChirpStackDataRateSensor(coord, dev_eui))
                new_entities.append(ChirpStackFrequencySensor(coord, dev_eui))
                new_entities.append(ChirpStackPacketLossSensor(coord, dev_eui))
                new_entities.append(ChirpStackBestGatewaySensor(coord, dev_eui))
                new_entities.append(ChirpStackPendingDownlinksSensor(coord, dev_eui))

            # Dynamic decoded payload sensors (numeric & string fields)
            for dev_eui, tel in coord.data.telemetry.items():
                if dev_eui not in coord.data.devices:
                    continue
                for key, val in tel.decoded_values.items():
                    if isinstance(val, bool) or key.lower() in ignored:
                        continue
                    if (dev_eui, key) not in known_decoded:
                        known_decoded.add((dev_eui, key))
                        new_entities.append(
                            ChirpStackDecodedPayloadSensor(
                                coord,
                                dev_eui,
                                key,
                                val,
                                unit_override=overrides.get(key.lower()),
                            )
                        )

            # Phase 4: Gateway sensors
            for gw_id in coord.data.gateways:
                if gw_id in known_gws:
                    continue
                known_gws.add(gw_id)
                new_entities.append(ChirpStackGatewayLastSeenSensor(coord, gw_id))
                new_entities.append(ChirpStackGatewayRxPacketsSensor(coord, gw_id))
                new_entities.append(ChirpStackGatewayTxPacketsSensor(coord, gw_id))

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


class ChirpStackTenantGatewaysCountSensor(ChirpStackTenantEntity, SensorEntity):
    """Diagnostic sensor showing total, online, and offline gateways in a tenant."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "tenant_gateways"

    def __init__(self, coordinator: ChirpStackTenantCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{coordinator.tenant_id}_gateways_count"

    @property
    def native_value(self) -> int | None:
        """Return total number of gateways in this tenant."""
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data.gateways)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return online and offline gateway counts."""
        if not self.coordinator.data:
            return {}
        gateways = self.coordinator.data.gateways.values()
        online = sum(1 for gw in gateways if self.coordinator.is_gateway_online(gw))
        total = len(self.coordinator.data.gateways)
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


class ChirpStackRssiSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic RSSI sensor populated from real-time uplinks (Phase 2)."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "rssi"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_rssi"

    @property
    def native_value(self) -> float | None:
        """Return best gateway RSSI from last uplink."""
        tel = self.telemetry
        return tel.rssi if tel else None


class ChirpStackSnrSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic LoRa SNR sensor populated from real-time uplinks (Phase 2)."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "snr"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_snr"

    @property
    def native_value(self) -> float | None:
        """Return best gateway SNR from last uplink."""
        tel = self.telemetry
        return tel.snr if tel else None


class ChirpStackFrameCounterSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic uplink frame counter (fCnt) sensor (Phase 2)."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "frame_counter"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_f_cnt"

    @property
    def native_value(self) -> int | None:
        """Return last uplink frame counter."""
        tel = self.telemetry
        return tel.f_cnt if tel else None


class ChirpStackDataRateSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic LoRaWAN Data Rate (DR) sensor from last uplink."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "data_rate"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_dr"

    @property
    def native_value(self) -> int | None:
        """Return LoRaWAN Data Rate index."""
        tel = self.telemetry
        return tel.dr if tel else None


class ChirpStackFrequencySensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic uplink radio frequency sensor in MHz."""

    _attr_device_class = SensorDeviceClass.FREQUENCY
    _attr_native_unit_of_measurement = UnitOfFrequency.MEGAHERTZ
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "frequency"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_frequency"

    @property
    def native_value(self) -> float | None:
        """Return last uplink frequency in MHz."""
        tel = self.telemetry
        if tel is None or tel.frequency is None:
            return None
        return round(tel.frequency / 1_000_000.0, 3)


class ChirpStackPacketLossSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic estimated packet loss percentage derived from fCnt gaps."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "packet_loss"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_packet_loss"

    @property
    def native_value(self) -> float | None:
        """Return percentage of missed frames since last counter reset."""
        tel = self.telemetry
        if tel is None or tel.total_frames <= 0:
            return None
        return round((tel.missed_frames / tel.total_frames) * 100.0, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose raw missed and total frame counts."""
        tel = self.telemetry
        if tel is None:
            return {}
        return {
            "missed_frames": tel.missed_frames,
            "total_frames": tel.total_frames,
        }


class ChirpStackDecodedPayloadSensor(ChirpStackDeviceEntity, SensorEntity):
    """Dynamic sensor created from decoded JSON `object` uplink fields."""

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
        payload_key: str,
        sample_value: Any,
        *,
        unit_override: str | None = None,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        self._payload_key = payload_key
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_payload_{payload_key}"
        self._attr_name = payload_key.replace("_", " ").strip().title()
        dev_class, unit, state_class = _infer_sensor_metadata(payload_key, sample_value)
        if unit_override:
            self._attr_device_class = None
            self._attr_native_unit_of_measurement = unit_override
            self._attr_state_class = (
                SensorStateClass.MEASUREMENT
                if isinstance(sample_value, (int, float))
                else None
            )
        else:
            self._attr_device_class = dev_class
            self._attr_native_unit_of_measurement = unit
            self._attr_state_class = state_class
        if _is_diagnostic_payload_key(payload_key):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> int | float | str | None:
        """Return the latest decoded value for this payload key."""
        tel = self.telemetry
        if tel is None:
            return None
        val = tel.decoded_values.get(self._payload_key)
        if isinstance(val, bool):
            return None
        if isinstance(val, (int, float, str)):
            return val
        return None


class ChirpStackBestGatewaySensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic sensor showing the gateway with strongest RSSI on the last uplink."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "best_gateway"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_best_gateway"

    @property
    def native_value(self) -> str | None:
        """Return gateway ID with best RSSI on last uplink."""
        tel = self.telemetry
        return tel.best_gateway_id if tel else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return gateway count, frequency, and data rate."""
        tel = self.telemetry
        if tel is None:
            return {}
        return {
            "gateway_count": tel.gateway_count,
            "frequency": tel.frequency,
            "dr": tel.dr,
        }


class ChirpStackPendingDownlinksSensor(ChirpStackDeviceEntity, SensorEntity):
    """Diagnostic sensor showing the number of queued downlinks for a device."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "pending_downlinks"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        dev_eui: str,
    ) -> None:
        super().__init__(coordinator, dev_eui)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{dev_eui}_pending_downlinks"

    @property
    def native_value(self) -> int | None:
        """Return number of pending downlinks in ChirpStack queue."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.pending_downlinks.get(self._dev_eui)


class ChirpStackGatewayLastSeenSensor(ChirpStackGatewayEntity, SensorEntity):
    """Diagnostic timestamp sensor for when a ChirpStack gateway was last seen."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "gateway_last_seen"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator, gateway_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_gw_{gateway_id}_last_seen"

    @property
    def native_value(self) -> datetime | None:
        """Return the UTC timestamp when this gateway was last seen."""
        gw = self.gateway
        return gw.last_seen_at if gw else None


class ChirpStackGatewayRxPacketsSensor(ChirpStackGatewayEntity, SensorEntity):
    """Diagnostic sensor showing 24h received packets for a ChirpStack gateway."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "gateway_rx_packets"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator, gateway_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_gw_{gateway_id}_rx_packets_24h"

    @property
    def native_value(self) -> int | None:
        """Return 24h RX packet count."""
        gw = self.gateway
        return gw.rx_packets_24h if gw else None


class ChirpStackGatewayTxPacketsSensor(ChirpStackGatewayEntity, SensorEntity):
    """Diagnostic sensor showing 24h transmitted packets for a ChirpStack gateway."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "gateway_tx_packets"

    def __init__(
        self,
        coordinator: ChirpStackTenantCoordinator,
        gateway_id: str,
    ) -> None:
        super().__init__(coordinator, gateway_id)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_gw_{gateway_id}_tx_packets_24h"

    @property
    def native_value(self) -> int | None:
        """Return 24h TX packet count."""
        gw = self.gateway
        return gw.tx_packets_24h if gw else None
