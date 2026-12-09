"""Tests for the async ChirpStack v4 gRPC client."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import grpc
import pytest
from chirpstack_api import api as chirpstack_api
from google.protobuf.timestamp_pb2 import Timestamp

from custom_components.chirpstack.api import (
    ChirpStackAuthError,
    ChirpStackClient,
    ChirpStackConnectionError,
    ChirpStackNotFoundError,
    ChirpStackPermissionError,
)
from custom_components.chirpstack.models import ApplicationInfo


def _make_ts(dt: datetime) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(dt)
    return ts


def _make_rpc_error(code: grpc.StatusCode, details: str = "boom") -> grpc.aio.AioRpcError:
    return grpc.aio.AioRpcError(
        code=code,
        initial_metadata=grpc.aio.Metadata(),
        trailing_metadata=grpc.aio.Metadata(),
        details=details,
    )


@pytest.mark.asyncio
async def test_list_tenants_paginates() -> None:
    """Ensure list_tenants paginates until total_count is reached."""
    page1 = chirpstack_api.ListTenantsResponse(
        total_count=3,
        result=[
            chirpstack_api.TenantListItem(id="t-1", name="Tenant 1"),
            chirpstack_api.TenantListItem(id="t-2", name="Tenant 2"),
        ],
    )
    page2 = chirpstack_api.ListTenantsResponse(
        total_count=3,
        result=[
            chirpstack_api.TenantListItem(id="t-3", name="Tenant 3"),
        ],
    )

    mock_stub = MagicMock()
    mock_stub.List = AsyncMock(side_effect=[page1, page2])

    client = ChirpStackClient("cs.local", 8080, use_tls=False)
    with (
        patch.object(client, "_ensure_channel", AsyncMock(return_value=MagicMock())),
        patch(
            "custom_components.chirpstack.api.chirpstack_api.TenantServiceStub",
            return_value=mock_stub,
        ),
    ):
        tenants = await client.list_tenants("global-key")

    assert [t.tenant_id for t in tenants] == ["t-1", "t-2", "t-3"]
    assert [t.name for t in tenants] == ["Tenant 1", "Tenant 2", "Tenant 3"]
    assert mock_stub.List.await_count == 2
    # Check auth header passed
    first_call_kwargs = mock_stub.List.await_args_list[0].kwargs
    assert first_call_kwargs["metadata"] == [("authorization", "Bearer global-key")]


@pytest.mark.asyncio
async def test_list_devices_online_offline_and_never_seen() -> None:
    """Ensure online, offline, and never-seen devices are all parsed accurately."""
    seen_dt = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    resp = chirpstack_api.ListDevicesResponse(
        total_count=3,
        result=[
            chirpstack_api.DeviceListItem(
                dev_eui="0102030405060708",
                name="Online Sensor",
                description="Living room",
                device_profile_id="dp-1",
                device_profile_name="TempSensor",
                last_seen_at=_make_ts(seen_dt),
                device_status=chirpstack_api.DeviceStatus(
                    margin=12,
                    external_power_source=False,
                    battery_level=87.5,
                ),
                tags={"room": "living"},
            ),
            chirpstack_api.DeviceListItem(
                dev_eui="1112131415161718",
                name="Mains Powered",
                device_profile_id="dp-2",
                device_profile_name="Relay",
                last_seen_at=_make_ts(seen_dt),
                device_status=chirpstack_api.DeviceStatus(
                    margin=5,
                    external_power_source=True,
                    battery_level=0.0,
                ),
            ),
            chirpstack_api.DeviceListItem(
                dev_eui="2122232425262728",
                name="Never Seen Sensor",
                device_profile_id="dp-1",
                device_profile_name="TempSensor",
            ),
        ],
    )

    mock_stub = MagicMock()
    mock_stub.List = AsyncMock(return_value=resp)

    app = ApplicationInfo(application_id="app-1", tenant_id="t-1", name="Home App")
    client = ChirpStackClient("cs.local", 8080, use_tls=False)
    with (
        patch.object(client, "_ensure_channel", AsyncMock(return_value=MagicMock())),
        patch(
            "custom_components.chirpstack.api.chirpstack_api.DeviceServiceStub",
            return_value=mock_stub,
        ),
    ):
        devices = await client.list_devices(app, "Tenant 1", "tenant-key")

    assert len(devices) == 3

    d0 = devices[0]
    assert d0.dev_eui == "0102030405060708"
    assert d0.last_seen_at == seen_dt
    assert d0.has_device_status is True
    assert d0.margin == 12
    assert d0.external_power_source is False
    assert d0.battery_level == 87.5
    assert d0.tags == {"room": "living"}

    d1 = devices[1]
    assert d1.external_power_source is True
    assert d1.battery_level is None  # externally powered

    d2 = devices[2]
    assert d2.dev_eui == "2122232425262728"
    assert d2.last_seen_at is None
    assert d2.has_device_status is False
    assert d2.battery_level is None
    assert d2.margin is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "expected_exc"),
    [
        (grpc.StatusCode.UNAUTHENTICATED, ChirpStackAuthError),
        (grpc.StatusCode.PERMISSION_DENIED, ChirpStackPermissionError),
        (grpc.StatusCode.NOT_FOUND, ChirpStackNotFoundError),
        (grpc.StatusCode.UNAVAILABLE, ChirpStackConnectionError),
        (grpc.StatusCode.DEADLINE_EXCEEDED, ChirpStackConnectionError),
    ],
)
async def test_grpc_error_mapping(
    code: grpc.StatusCode, expected_exc: type[Exception]
) -> None:
    """Verify gRPC status codes map to typed ChirpStack exceptions."""
    mock_stub = MagicMock()
    mock_stub.Get = AsyncMock(side_effect=_make_rpc_error(code))

    client = ChirpStackClient("cs.local", 8080, use_tls=False)
    with (
        patch.object(client, "_ensure_channel", AsyncMock(return_value=MagicMock())),
        patch(
            "custom_components.chirpstack.api.chirpstack_api.TenantServiceStub",
            return_value=mock_stub,
        ),
        pytest.raises(expected_exc),
    ):
        await client.get_tenant("t-1", "bad-key")
