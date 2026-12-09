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
    rx_packets_24h: int | None = None
    tx_packets_24h: int | None = None


@dataclass(slots=True, frozen=True)
class MulticastGroupInfo:
    """ChirpStack LoRaWAN multicast group metadata."""

    multicast_group_id: str
    application_id: str
    name: str
    region: str = ""
    group_type: str = ""


@dataclass(slots=True)
class DeviceTelemetry:
    """Real-time telemetry & decoded payload state for a LoRaWAN device."""

    dev_eui: str
    last_uplink_at: datetime | None = None
    f_cnt: int | None = None
    f_port: int | None = None
    dr: int | None = None
    frequency: int | None = None
    rssi: float | None = None
    snr: float | None = None
    gateway_count: int | None = None
    best_gateway_id: str | None = None
    dev_addr: str | None = None
    missed_frames: int = 0
    total_frames: int = 0
    decoded_values: dict[str, Any] = field(default_factory=dict)
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize telemetry for persistent storage across HA restarts."""
        return {
            "dev_eui": self.dev_eui,
            "last_uplink_at": self.last_uplink_at.isoformat()
            if self.last_uplink_at
            else None,
            "f_cnt": self.f_cnt,
            "f_port": self.f_port,
            "dr": self.dr,
            "frequency": self.frequency,
            "rssi": self.rssi,
            "snr": self.snr,
            "gateway_count": self.gateway_count,
            "best_gateway_id": self.best_gateway_id,
            "dev_addr": self.dev_addr,
            "missed_frames": self.missed_frames,
            "total_frames": self.total_frames,
            "decoded_values": dict(self.decoded_values),
            "latitude": self.latitude,
            "longitude": self.longitude,
            "altitude": self.altitude,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeviceTelemetry:
        """Deserialize persisted telemetry from Home Assistant Store."""
        raw_ts = data.get("last_uplink_at")
        last_uplink_at = datetime.fromisoformat(raw_ts) if isinstance(raw_ts, str) else None
        return cls(
            dev_eui=str(data["dev_eui"]),
            last_uplink_at=last_uplink_at,
            f_cnt=data.get("f_cnt"),
            f_port=data.get("f_port"),
            dr=data.get("dr"),
            frequency=data.get("frequency"),
            rssi=data.get("rssi"),
            snr=data.get("snr"),
            gateway_count=data.get("gateway_count"),
            best_gateway_id=data.get("best_gateway_id"),
            dev_addr=data.get("dev_addr"),
            missed_frames=int(data.get("missed_frames") or 0),
            total_frames=int(data.get("total_frames") or 0),
            decoded_values=dict(data.get("decoded_values") or {}),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            altitude=data.get("altitude"),
        )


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
    multicast_groups: dict[str, MulticastGroupInfo] = field(default_factory=dict)
    pending_downlinks: dict[str, int] = field(default_factory=dict)  # keyed by dev_eui
    disabled_devices: dict[str, bool] = field(default_factory=dict)  # keyed by dev_eui
    profiles: dict[str, DeviceProfileInfo] = field(default_factory=dict)
    telemetry: dict[str, DeviceTelemetry] = field(default_factory=dict)  # keyed by dev_eui


@dataclass(slots=True)
class HubRuntimeData:
    """Runtime data attached to a ChirpStack Hub ConfigEntry."""

    client: ChirpStackClient
    coordinators: dict[str, ChirpStackTenantCoordinator] = field(default_factory=dict)
    webhook_id: str | None = None
    mqtt_unsub: Any = None
