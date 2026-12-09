"""Shared pytest fixtures for ChirpStack integration tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.chirpstack.models import (
    ApplicationInfo,
    DeviceInfo,
    DeviceProfileInfo,
    GatewayInfo,
    TenantInfo,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom_components in Home Assistant tests."""


@pytest.fixture
def sample_tenants() -> list[TenantInfo]:
    """Return sample ChirpStack tenants."""
    return [
        TenantInfo(
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            name="Primary Tenant",
            description="Main tenant",
        ),
        TenantInfo(
            tenant_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            name="Secondary Tenant",
            description="Other tenant",
        ),
    ]


@pytest.fixture
def sample_applications() -> list[ApplicationInfo]:
    """Return sample ChirpStack applications."""
    return [
        ApplicationInfo(
            application_id="app-1111",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            name="Smart Sensors",
            description="Environmental sensors",
        ),
        ApplicationInfo(
            application_id="app-2222",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            name="Empty App",
            description="No devices yet",
        ),
    ]


@pytest.fixture
def sample_devices() -> list[DeviceInfo]:
    """Return online, offline, and never-seen LoRaWAN devices."""
    now = datetime.now(UTC)
    return [
        DeviceInfo(
            dev_eui="0102030405060708",
            name="Kitchen Temp",
            description="Online sensor",
            application_id="app-1111",
            application_name="Smart Sensors",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            tenant_name="Primary Tenant",
            device_profile_id="dp-1",
            device_profile_name="Milesight EM300",
            last_seen_at=now - timedelta(minutes=2),
            has_device_status=True,
            margin=11,
            external_power_source=False,
            battery_level=94.0,
            tags={"floor": "1"},
        ),
        DeviceInfo(
            dev_eui="1112131415161718",
            name="Garage Door",
            description="Offline sensor",
            application_id="app-1111",
            application_name="Smart Sensors",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            tenant_name="Primary Tenant",
            device_profile_id="dp-1",
            device_profile_name="Milesight EM300",
            last_seen_at=now - timedelta(days=3),
            has_device_status=True,
            margin=4,
            external_power_source=False,
            battery_level=32.0,
            tags={},
        ),
        DeviceInfo(
            dev_eui="2122232425262728",
            name="New Provisioned Node",
            description="Never joined",
            application_id="app-1111",
            application_name="Smart Sensors",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            tenant_name="Primary Tenant",
            device_profile_id="dp-1",
            device_profile_name="Milesight EM300",
            last_seen_at=None,
            has_device_status=False,
            margin=None,
            external_power_source=None,
            battery_level=None,
            tags={},
        ),
    ]


@pytest.fixture
def sample_profile() -> DeviceProfileInfo:
    """Return a sample device profile with 10-minute uplink interval."""
    return DeviceProfileInfo(
        device_profile_id="dp-1",
        name="Milesight EM300",
        uplink_interval=600,
    )


@pytest.fixture
def sample_gateways() -> list[GatewayInfo]:
    """Return online and offline sample ChirpStack gateways."""
    now = datetime.now(UTC)
    return [
        GatewayInfo(
            gateway_id="aabbccddeeff0011",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            tenant_name="Primary Tenant",
            name="Roof Gateway",
            description="RAK7289",
            state="ONLINE",
            last_seen_at=now - timedelta(seconds=15),
            latitude=12.9716,
            longitude=77.5946,
            altitude=920.0,
        ),
        GatewayInfo(
            gateway_id="1100ffeeddccbbaa",
            tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
            tenant_name="Primary Tenant",
            name="Backup Gateway",
            description="Offline unit",
            state="OFFLINE",
            last_seen_at=now - timedelta(hours=5),
        ),
    ]


@pytest.fixture
def mock_chirpstack_client(
    sample_tenants: list[TenantInfo],
    sample_applications: list[ApplicationInfo],
    sample_devices: list[DeviceInfo],
    sample_profile: DeviceProfileInfo,
    sample_gateways: list[GatewayInfo],
) -> Generator[MagicMock]:
    """Patch ChirpStackClient across integration modules."""
    client = MagicMock()
    client.list_tenants = AsyncMock(return_value=sample_tenants)
    client.get_tenant = AsyncMock(
        side_effect=lambda tid, _key: next(
            (t for t in sample_tenants if t.tenant_id == tid), sample_tenants[0]
        )
    )
    client.list_applications = AsyncMock(return_value=sample_applications)
    client.list_devices = AsyncMock(
        side_effect=lambda app, _tname, _key: [
            d for d in sample_devices if d.application_id == app.application_id
        ]
    )
    client.list_gateways = AsyncMock(return_value=sample_gateways)
    client.get_device_profile = AsyncMock(return_value=sample_profile)
    client.enqueue_downlink = AsyncMock(return_value="queue-item-123")
    client.flush_queue = AsyncMock(return_value=None)
    client.get_queue = AsyncMock(return_value=[])
    client.async_close = AsyncMock()

    with (
        patch(
            "custom_components.chirpstack.ChirpStackClient",
            return_value=client,
        ),
        patch(
            "custom_components.chirpstack.config_flow.ChirpStackClient",
            return_value=client,
        ),
    ):
        yield client
