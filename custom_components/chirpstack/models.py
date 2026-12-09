"""Data models for the ChirpStack integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import ChirpStackClient
    from .coordinator import ChirpStackTenantCoordinator


@dataclass(slots=True, frozen=True)
class TenantInfo:
    """ChirpStack tenant metadata."""

    tenant_id: str
    name: str
    description: str = ""


@dataclass(slots=True, frozen=True)
class ApplicationInfo:
    """ChirpStack application metadata."""

    application_id: str
    tenant_id: str
    name: str
    description: str = ""


@dataclass(slots=True, frozen=True)
class DeviceProfileInfo:
    """Subset of ChirpStack device profile metadata."""

    device_profile_id: str
    name: str
    uplink_interval: int = 0  # seconds; 0 means unset


@dataclass(slots=True, frozen=True)
class DeviceInfo:
    """ChirpStack LoRaWAN device state from DeviceService.List."""

    dev_eui: str
    name: str
    description: str
    application_id: str
    application_name: str
    tenant_id: str
    tenant_name: str
    device_profile_id: str
    device_profile_name: str
    last_seen_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    has_device_status: bool = False
    margin: int | None = None
    external_power_source: bool | None = None
    battery_level: float | None = None
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class GatewayInfo:
    """ChirpStack LoRaWAN gateway state from GatewayService.List."""

    gateway_id: str
    tenant_id: str
    tenant_name: str
    name: str
    description: str = ""
    state: str = "NEVER_SEEN"  # NEVER_SEEN, ONLINE, OFFLINE
    last_seen_at: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    properties: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class DeviceTelemetry:
    """Real-time telemetry & decoded payload state for a LoRaWAN device (Phase 2)."""

    dev_eui: str
    last_uplink_at: datetime | None = None
    f_cnt: int | None = None
    f_port: int | None = None
    dr: int | None = None
    frequency: int | None = None
    rssi: float | None = None
    snr: float | None = None
    gateway_count: int | None = None
    dev_addr: str | None = None
    decoded_values: dict[str, Any] = field(default_factory=dict)
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None


@dataclass(slots=True, frozen=True)
class QueueItemInfo:
    """Downlink queue item returned by DeviceService.GetQueue."""

    item_id: str
    dev_eui: str
    f_port: int
    confirmed: bool
    is_pending: bool
    f_cnt_down: int


@dataclass(slots=True)
class TenantSnapshot:
    """Full point-in-time snapshot for a single ChirpStack tenant."""

    tenant: TenantInfo
    applications: dict[str, ApplicationInfo] = field(default_factory=dict)
    devices: dict[str, DeviceInfo] = field(default_factory=dict)  # keyed by dev_eui
    gateways: dict[str, GatewayInfo] = field(default_factory=dict)  # keyed by gateway_id
    profiles: dict[str, DeviceProfileInfo] = field(default_factory=dict)
    telemetry: dict[str, DeviceTelemetry] = field(default_factory=dict)  # keyed by dev_eui


@dataclass(slots=True)
class HubRuntimeData:
    """Runtime data attached to a ChirpStack Hub ConfigEntry."""

    client: ChirpStackClient
    coordinators: dict[str, ChirpStackTenantCoordinator] = field(default_factory=dict)
    webhook_id: str | None = None
    mqtt_unsub: Any = None
