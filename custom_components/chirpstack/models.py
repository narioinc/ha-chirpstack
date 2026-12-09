"""Data models for the ChirpStack integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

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
    """Subset of ChirpStack device profile metadata needed for Phase 1."""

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


@dataclass(slots=True)
class TenantSnapshot:
    """Full point-in-time snapshot for a single ChirpStack tenant."""

    tenant: TenantInfo
    applications: dict[str, ApplicationInfo] = field(default_factory=dict)
    devices: dict[str, DeviceInfo] = field(default_factory=dict)  # keyed by dev_eui
    profiles: dict[str, DeviceProfileInfo] = field(default_factory=dict)


@dataclass(slots=True)
class HubRuntimeData:
    """Runtime data attached to a ChirpStack Hub ConfigEntry."""

    client: ChirpStackClient
    coordinators: dict[str, ChirpStackTenantCoordinator] = field(default_factory=dict)
