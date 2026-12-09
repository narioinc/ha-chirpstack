"""Async gRPC client for ChirpStack v4."""

from __future__ import annotations

import asyncio
import ssl
from datetime import UTC, datetime, timedelta
from typing import Any

import grpc
from chirpstack_api import api as chirpstack_api
from chirpstack_api import common as chirpstack_common
from google.protobuf import struct_pb2, timestamp_pb2

from .const import GRPC_TIMEOUT_SECONDS, PAGE_SIZE
from .models import (
    ApplicationInfo,
    DeviceInfo,
    DeviceProfileInfo,
    GatewayInfo,
    MulticastGroupInfo,
    QueueItemInfo,
    TenantInfo,
)

_GATEWAY_STATE_MAP: dict[int, str] = {
    0: "NEVER_SEEN",
    1: "OFFLINE",
    2: "ONLINE",
}


class ChirpStackError(Exception):
    """Base exception for ChirpStack API errors."""


class ChirpStackConnectionError(ChirpStackError):
    """Raised when the ChirpStack server cannot be reached or times out."""


class ChirpStackAuthError(ChirpStackError):
    """Raised when the API key is invalid or expired."""


class ChirpStackPermissionError(ChirpStackError):
    """Raised when the API key lacks permission for the requested resource."""


class ChirpStackNotFoundError(ChirpStackError):
    """Raised when the requested tenant, application, or profile is not found."""


def _auth_metadata(api_key: str) -> list[tuple[str, str]]:
    """Build gRPC bearer authorization metadata."""
    return [("authorization", f"Bearer {api_key.strip()}")]


def _proto_timestamp_to_datetime(msg: Any, field_name: str) -> datetime | None:
    """Convert an optional protobuf Timestamp field to a UTC datetime."""
    if not msg.HasField(field_name):
        return None
    ts = getattr(msg, field_name)
    if ts.seconds == 0 and ts.nanos == 0:
        return None
    return ts.ToDatetime(tzinfo=UTC)


def _fetch_server_certificate_pem(host: str, port: int) -> bytes:
    """Fetch a server's TLS certificate in PEM format (runs in executor)."""
    pem = ssl.get_server_certificate((host, port))
    return pem.encode("utf-8")


def _map_rpc_error(err: grpc.aio.AioRpcError) -> ChirpStackError:
    """Map gRPC errors to typed ChirpStack exceptions."""
    code = err.code()
    details = err.details() or str(err)
    if code == grpc.StatusCode.UNAUTHENTICATED:
        return ChirpStackAuthError(details)
    if code == grpc.StatusCode.PERMISSION_DENIED:
        return ChirpStackPermissionError(details)
    if code == grpc.StatusCode.NOT_FOUND:
        return ChirpStackNotFoundError(details)
    if code in (
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
        grpc.StatusCode.CANCELLED,
    ):
        return ChirpStackConnectionError(details)
    return ChirpStackError(f"{code.name}: {details}")


class ChirpStackClient:
    """Async gRPC client for a single ChirpStack v4 server hub."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        use_tls: bool = True,
        verify_ssl: bool = True,
        timeout: float = GRPC_TIMEOUT_SECONDS,
    ) -> None:
        self._host = host.strip()
        self._port = port
        self._use_tls = use_tls
        self._verify_ssl = verify_ssl
        self._timeout = timeout
        self._channel: grpc.aio.Channel | None = None
        self._lock = asyncio.Lock()

    @property
    def target(self) -> str:
        """Return the host:port target string."""
        return f"{self._host}:{self._port}"

    async def _ensure_channel(self) -> grpc.aio.Channel:
        """Create and cache the async gRPC channel."""
        if self._channel is not None:
            return self._channel

        async with self._lock:
            if self._channel is not None:
                return self._channel

            if not self._use_tls:
                self._channel = grpc.aio.insecure_channel(self.target)
            elif self._verify_ssl:
                credentials = grpc.ssl_channel_credentials()
                self._channel = grpc.aio.secure_channel(self.target, credentials)
            else:
                try:
                    pem = await asyncio.to_thread(
                        _fetch_server_certificate_pem, self._host, self._port
                    )
                except OSError as err:
                    raise ChirpStackConnectionError(
                        f"Failed to retrieve TLS certificate from {self.target}: {err}"
                    ) from err
                credentials = grpc.ssl_channel_credentials(root_certificates=pem)
                self._channel = grpc.aio.secure_channel(self.target, credentials)

            return self._channel

    async def async_close(self) -> None:
        """Close the underlying gRPC channel."""
        if self._channel is not None:
            channel = self._channel
            self._channel = None
            await channel.close()

    async def list_tenants(self, api_key: str) -> list[TenantInfo]:
        """List all tenants on the ChirpStack server (requires Global API key)."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.TenantServiceStub(channel)
        metadata = _auth_metadata(api_key)

        tenants: list[TenantInfo] = []
        offset = 0
        while True:
            req = chirpstack_api.ListTenantsRequest(limit=PAGE_SIZE, offset=offset)
            try:
                resp = await stub.List(req, metadata=metadata, timeout=self._timeout)
            except grpc.aio.AioRpcError as err:
                raise _map_rpc_error(err) from err

            for item in resp.result:
                tenants.append(
                    TenantInfo(
                        tenant_id=item.id,
                        name=item.name or item.id,
                        description=getattr(item, "description", ""),
                    )
                )

            offset += len(resp.result)
            if not resp.result or offset >= resp.total_count:
                break

        return tenants

    async def get_tenant(self, tenant_id: str, api_key: str) -> TenantInfo:
        """Fetch a single tenant by UUID (works with Global or Tenant API key)."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.TenantServiceStub(channel)
        metadata = _auth_metadata(api_key)

        req = chirpstack_api.GetTenantRequest(id=tenant_id)
        try:
            resp = await stub.Get(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        tenant = resp.tenant
        return TenantInfo(
            tenant_id=tenant.id or tenant_id,
            name=tenant.name or tenant_id,
            description=tenant.description,
        )

    async def list_applications(
        self, tenant_id: str, api_key: str
    ) -> list[ApplicationInfo]:
        """List all applications belonging to a tenant."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.ApplicationServiceStub(channel)
        metadata = _auth_metadata(api_key)

        apps: list[ApplicationInfo] = []
        offset = 0
        while True:
            req = chirpstack_api.ListApplicationsRequest(
                limit=PAGE_SIZE,
                offset=offset,
                tenant_id=tenant_id,
            )
            try:
                resp = await stub.List(req, metadata=metadata, timeout=self._timeout)
            except grpc.aio.AioRpcError as err:
                raise _map_rpc_error(err) from err

            for item in resp.result:
                apps.append(
                    ApplicationInfo(
                        application_id=item.id,
                        tenant_id=tenant_id,
                        name=item.name or item.id,
                        description=item.description,
                    )
                )

            offset += len(resp.result)
            if not resp.result or offset >= resp.total_count:
                break

        return apps

    async def list_devices(
        self,
        application: ApplicationInfo,
        tenant_name: str,
        api_key: str,
    ) -> list[DeviceInfo]:
        """List all devices (online and offline) belonging to an application."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        devices: list[DeviceInfo] = []
        offset = 0
        while True:
            req = chirpstack_api.ListDevicesRequest(
                limit=PAGE_SIZE,
                offset=offset,
                application_id=application.application_id,
            )
            try:
                resp = await stub.List(req, metadata=metadata, timeout=self._timeout)
            except grpc.aio.AioRpcError as err:
                raise _map_rpc_error(err) from err

            for item in resp.result:
                has_status = item.HasField("device_status")
                margin: int | None = None
                external_power: bool | None = None
                battery: float | None = None

                if has_status:
                    status = item.device_status
                    margin = int(status.margin)
                    external_power = bool(status.external_power_source)
                    raw_battery = float(status.battery_level)
                    # ChirpStack v4 uses -1 when battery level is unavailable
                    if raw_battery >= 0.0 and not external_power:
                        battery = round(raw_battery, 1)

                devices.append(
                    DeviceInfo(
                        dev_eui=item.dev_eui,
                        name=item.name or item.dev_eui,
                        description=item.description,
                        application_id=application.application_id,
                        application_name=application.name,
                        tenant_id=application.tenant_id,
                        tenant_name=tenant_name,
                        device_profile_id=item.device_profile_id,
                        device_profile_name=item.device_profile_name,
                        last_seen_at=_proto_timestamp_to_datetime(item, "last_seen_at"),
                        created_at=_proto_timestamp_to_datetime(item, "created_at"),
                        updated_at=_proto_timestamp_to_datetime(item, "updated_at"),
                        has_device_status=has_status,
                        margin=margin,
                        external_power_source=external_power,
                        battery_level=battery,
                        tags=dict(item.tags),
                    )
                )

            offset += len(resp.result)
            if not resp.result or offset >= resp.total_count:
                break

        return devices

    async def get_device_profile(
        self, device_profile_id: str, api_key: str
    ) -> DeviceProfileInfo:
        """Fetch a device profile to obtain uplink_interval."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceProfileServiceStub(channel)
        metadata = _auth_metadata(api_key)

        req = chirpstack_api.GetDeviceProfileRequest(id=device_profile_id)
        try:
            resp = await stub.Get(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        dp = resp.device_profile
        return DeviceProfileInfo(
            device_profile_id=dp.id or device_profile_id,
            name=dp.name or device_profile_id,
            uplink_interval=int(getattr(dp, "uplink_interval", 0) or 0),
        )

    # --- Phase 3: Downlink Queue Control ---

    async def enqueue_downlink(
        self,
        dev_eui: str,
        f_port: int,
        api_key: str,
        *,
        data: bytes = b"",
        confirmed: bool = False,
        json_object: dict[str, Any] | None = None,
    ) -> str:
        """Enqueue a downlink frame to a LoRaWAN device. Returns queue item ID."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        item_kwargs: dict[str, Any] = {
            "dev_eui": dev_eui,
            "f_port": f_port,
            "confirmed": confirmed,
        }
        if json_object is not None:
            proto_struct = struct_pb2.Struct()
            proto_struct.update(json_object)
            item_kwargs["object"] = proto_struct
        else:
            item_kwargs["data"] = data

        req = chirpstack_api.EnqueueDeviceQueueItemRequest(
            queue_item=chirpstack_api.DeviceQueueItem(**item_kwargs)
        )
        try:
            resp = await stub.Enqueue(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        return str(resp.id)

    async def flush_queue(self, dev_eui: str, api_key: str) -> None:
        """Flush all pending downlink queue items for a LoRaWAN device."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        req = chirpstack_api.FlushDeviceQueueRequest(dev_eui=dev_eui)
        try:
            await stub.FlushQueue(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

    async def get_queue(self, dev_eui: str, api_key: str) -> list[QueueItemInfo]:
        """List pending downlink queue items for a LoRaWAN device."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        req = chirpstack_api.GetDeviceQueueItemsRequest(dev_eui=dev_eui)
        try:
            resp = await stub.GetQueue(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        return [
            QueueItemInfo(
                item_id=item.id,
                dev_eui=item.dev_eui or dev_eui,
                f_port=int(item.f_port),
                confirmed=bool(item.confirmed),
                is_pending=bool(item.is_pending),
                f_cnt_down=int(item.f_cnt_down),
            )
            for item in resp.result
        ]

    # --- Phase 4: Gateways ---

    async def list_gateways(
        self, tenant_id: str, tenant_name: str, api_key: str
    ) -> list[GatewayInfo]:
        """List all gateways belonging to a tenant."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.GatewayServiceStub(channel)
        metadata = _auth_metadata(api_key)

        gateways: list[GatewayInfo] = []
        offset = 0
        while True:
            req = chirpstack_api.ListGatewaysRequest(
                limit=PAGE_SIZE,
                offset=offset,
                tenant_id=tenant_id,
            )
            try:
                resp = await stub.List(req, metadata=metadata, timeout=self._timeout)
            except grpc.aio.AioRpcError as err:
                raise _map_rpc_error(err) from err

            for item in resp.result:
                lat: float | None = None
                lon: float | None = None
                alt: float | None = None
                if item.HasField("location"):
                    loc = item.location
                    if loc.latitude != 0.0 or loc.longitude != 0.0:
                        lat = float(loc.latitude)
                        lon = float(loc.longitude)
                        alt = float(loc.altitude) if loc.altitude else None

                state_name = _GATEWAY_STATE_MAP.get(int(item.state), "NEVER_SEEN")
                gateways.append(
                    GatewayInfo(
                        gateway_id=item.gateway_id,
                        tenant_id=item.tenant_id or tenant_id,
                        tenant_name=tenant_name,
                        name=item.name or item.gateway_id,
                        description=item.description,
                        state=state_name,
                        last_seen_at=_proto_timestamp_to_datetime(item, "last_seen_at"),
                        latitude=lat,
                        longitude=lon,
                        altitude=alt,
                        properties=dict(item.properties),
                    )
                )

            offset += len(resp.result)
            if not resp.result or offset >= resp.total_count:
                break

        return gateways

    async def get_gateway_metrics(
        self, gateway_id: str, api_key: str
    ) -> tuple[int, int]:
        """Fetch 24h RX and TX packet counts for a gateway via GatewayService.GetMetrics."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.GatewayServiceStub(channel)
        metadata = _auth_metadata(api_key)

        now = datetime.now(UTC)
        start_ts = timestamp_pb2.Timestamp()
        start_ts.FromDatetime(now - timedelta(hours=24))
        end_ts = timestamp_pb2.Timestamp()
        end_ts.FromDatetime(now)

        req = chirpstack_api.GetGatewayMetricsRequest(
            gateway_id=gateway_id,
            start=start_ts,
            end=end_ts,
            aggregation=chirpstack_common.Aggregation.HOUR,
        )
        try:
            resp = await stub.GetMetrics(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        def _sum_metric(metric: Any) -> int:
            total = 0.0
            for ds in getattr(metric, "datasets", []):
                total += sum(float(v) for v in getattr(ds, "data", []))
            return int(round(total))

        rx_total = _sum_metric(resp.rx_packets) if resp.HasField("rx_packets") else 0
        tx_total = _sum_metric(resp.tx_packets) if resp.HasField("tx_packets") else 0
        return rx_total, tx_total

    # --- Multicast Groups ---

    async def list_multicast_groups(
        self, application_id: str, api_key: str
    ) -> list[MulticastGroupInfo]:
        """List multicast groups belonging to an application."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.MulticastGroupServiceStub(channel)
        metadata = _auth_metadata(api_key)

        groups: list[MulticastGroupInfo] = []
        offset = 0
        while True:
            req = chirpstack_api.ListMulticastGroupsRequest(
                limit=PAGE_SIZE,
                offset=offset,
                application_id=application_id,
            )
            try:
                resp = await stub.List(req, metadata=metadata, timeout=self._timeout)
            except grpc.aio.AioRpcError as err:
                raise _map_rpc_error(err) from err

            for item in resp.result:
                groups.append(
                    MulticastGroupInfo(
                        multicast_group_id=item.id,
                        application_id=application_id,
                        name=item.name or item.id,
                        region=str(getattr(item, "region", "")),
                        group_type=str(getattr(item, "group_type", "")),
                    )
                )

            offset += len(resp.result)
            if not resp.result or offset >= resp.total_count:
                break

        return groups

    async def enqueue_multicast_downlink(
        self,
        multicast_group_id: str,
        f_port: int,
        data: bytes,
        api_key: str,
    ) -> str:
        """Enqueue a downlink frame to a ChirpStack multicast group."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.MulticastGroupServiceStub(channel)
        metadata = _auth_metadata(api_key)

        req = chirpstack_api.EnqueueMulticastGroupQueueItemRequest(
            queue_item=chirpstack_api.MulticastGroupQueueItem(
                multicast_group_id=multicast_group_id,
                f_port=f_port,
                data=data,
            )
        )
        try:
            resp = await stub.Enqueue(req, metadata=metadata, timeout=self._timeout)
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        return str(resp.f_cnt)

    # --- Device Management ---

    async def get_device_disabled(self, dev_eui: str, api_key: str) -> bool:
        """Return True if a LoRaWAN device is disabled in ChirpStack."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        try:
            resp = await stub.Get(
                chirpstack_api.GetDeviceRequest(dev_eui=dev_eui),
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

        return bool(resp.device.is_disabled)

    async def configure_http_integration(
        self,
        application_id: str,
        endpoint_url: str,
        api_key: str,
    ) -> str:
        """Create or update a ChirpStack Application HTTP integration with endpoint_url.

        Returns 'created', 'updated', or 'already_configured'.
        """
        channel = await self._ensure_channel()
        stub = chirpstack_api.ApplicationServiceStub(channel)
        metadata = _auth_metadata(api_key)
        clean_url = endpoint_url.strip()

        try:
            get_resp = await stub.GetHttpIntegration(
                chirpstack_api.GetHttpIntegrationRequest(application_id=application_id),
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as err:
            if err.code() != grpc.StatusCode.NOT_FOUND:
                raise _map_rpc_error(err) from err

            integration = chirpstack_api.HttpIntegration(
                application_id=application_id,
                encoding=chirpstack_api.Encoding.JSON,
                event_endpoint_url=clean_url,
            )
            try:
                await stub.CreateHttpIntegration(
                    chirpstack_api.CreateHttpIntegrationRequest(integration=integration),
                    metadata=metadata,
                    timeout=self._timeout,
                )
            except grpc.aio.AioRpcError as create_err:
                raise _map_rpc_error(create_err) from create_err
            return "created"

        integration = get_resp.integration
        existing_urls = [
            u.strip() for u in integration.event_endpoint_url.split(",") if u.strip()
        ]
        if clean_url in existing_urls:
            return "already_configured"

        existing_urls.append(clean_url)
        integration.event_endpoint_url = ",".join(existing_urls)
        integration.encoding = chirpstack_api.Encoding.JSON
        try:
            await stub.UpdateHttpIntegration(
                chirpstack_api.UpdateHttpIntegrationRequest(integration=integration),
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as update_err:
            raise _map_rpc_error(update_err) from update_err
        return "updated"

    async def set_device_disabled(
        self, dev_eui: str, is_disabled: bool, api_key: str
    ) -> None:
        """Enable or disable a LoRaWAN device in ChirpStack."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        try:
            get_resp = await stub.Get(
                chirpstack_api.GetDeviceRequest(dev_eui=dev_eui),
                metadata=metadata,
                timeout=self._timeout,
            )
            device = get_resp.device
            device.is_disabled = is_disabled
            await stub.Update(
                chirpstack_api.UpdateDeviceRequest(device=device),
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err

    async def reset_frame_counters(self, dev_eui: str, api_key: str) -> None:
        """Reset uplink and downlink frame counters for an activated device."""
        channel = await self._ensure_channel()
        stub = chirpstack_api.DeviceServiceStub(channel)
        metadata = _auth_metadata(api_key)

        try:
            get_resp = await stub.GetActivation(
                chirpstack_api.GetDeviceActivationRequest(dev_eui=dev_eui),
                metadata=metadata,
                timeout=self._timeout,
            )
            if not get_resp.HasField("device_activation"):
                raise ChirpStackNotFoundError(
                    f"Device {dev_eui} has no active session to reset"
                )
            activation = get_resp.device_activation
            activation.f_cnt_up = 0
            activation.n_f_cnt_down = 0
            activation.a_f_cnt_down = 0
            await stub.Activate(
                chirpstack_api.ActivateDeviceRequest(device_activation=activation),
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as err:
            raise _map_rpc_error(err) from err
