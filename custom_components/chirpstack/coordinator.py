"""DataUpdateCoordinator for a ChirpStack tenant subentry."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ChirpStackAuthError,
    ChirpStackClient,
    ChirpStackConnectionError,
    ChirpStackError,
    ChirpStackNotFoundError,
    ChirpStackPermissionError,
)
from .const import (
    CONF_API_KEY,
    CONF_HUB_NAME,
    CONF_OFFLINE_FALLBACK_HOURS,
    CONF_OFFLINE_MULTIPLIER,
    CONF_SCAN_INTERVAL,
    CONF_TENANT_ID,
    CONF_TENANT_NAME,
    DEFAULT_OFFLINE_FALLBACK_HOURS,
    DEFAULT_OFFLINE_MULTIPLIER,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_OFFLINE_THRESHOLD_SECONDS,
    PROFILE_CACHE_TTL,
    TELEMETRY_STORE_VERSION,
)
from .models import (
    ApplicationInfo,
    DeviceInfo,
    DeviceProfileInfo,
    DeviceTelemetry,
    GatewayInfo,
    MulticastGroupInfo,
    TenantInfo,
    TenantSnapshot,
)
from .telemetry import parse_uplink_telemetry

if TYPE_CHECKING:
    from .models import HubRuntimeData

_LOGGER = logging.getLogger(__name__)


def hub_device_identifier(entry_id: str) -> tuple[str, str]:
    """Return the device registry identifier for a ChirpStack server hub."""
    return (DOMAIN, f"hub_{entry_id}")


def tenant_device_identifier(entry_id: str, tenant_id: str) -> tuple[str, str]:
    """Return the device registry identifier for a ChirpStack tenant."""
    return (DOMAIN, f"tenant_{entry_id}_{tenant_id}")


def app_device_identifier(entry_id: str, application_id: str) -> tuple[str, str]:
    """Return the device registry identifier for a ChirpStack application."""
    return (DOMAIN, f"app_{entry_id}_{application_id}")


def lorawan_device_identifier(entry_id: str, dev_eui: str) -> tuple[str, str]:
    """Return the device registry identifier for a LoRaWAN device."""
    return (DOMAIN, f"device_{entry_id}_{dev_eui}")


def gateway_device_identifier(entry_id: str, gateway_id: str) -> tuple[str, str]:
    """Return the device registry identifier for a LoRaWAN gateway."""
    return (DOMAIN, f"gateway_{entry_id}_{gateway_id}")


class ChirpStackTenantCoordinator(DataUpdateCoordinator[TenantSnapshot]):
    """Coordinator managing polling, real-time events, and registry sync for one tenant."""

    config_entry: ConfigEntry[HubRuntimeData]

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry[HubRuntimeData],
        subentry: ConfigSubentry,
        client: ChirpStackClient,
    ) -> None:
        self.subentry = subentry
        self.client = client
        self.tenant_id: str = subentry.data[CONF_TENANT_ID]
        self.tenant_name: str = subentry.data.get(CONF_TENANT_NAME) or subentry.title
        self._profile_cache: dict[str, tuple[DeviceProfileInfo, datetime]] = {}
        self._telemetry_cache: dict[str, DeviceTelemetry] = {}
        self._telemetry_store: Store[dict[str, Any]] = Store(
            hass,
            TELEMETRY_STORE_VERSION,
            f"{DOMAIN}.{config_entry.entry_id}.{subentry.subentry_id}.telemetry",
        )
        self._event_listeners: dict[str, list[Callable[[str, dict[str, Any]], None]]] = {}

        scan_interval = int(
            config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"ChirpStack {self.tenant_name}",
            update_interval=timedelta(seconds=scan_interval),
        )

    @property
    def uses_tenant_api_key(self) -> bool:
        """Return True if this tenant subentry uses its own API key."""
        return bool(self.subentry.data.get(CONF_API_KEY))

    @property
    def api_key(self) -> str:
        """Resolve the effective API key for this tenant."""
        tenant_key = self.subentry.data.get(CONF_API_KEY)
        if tenant_key:
            return str(tenant_key)
        hub_key = self.config_entry.data.get(CONF_API_KEY)
        if hub_key:
            return str(hub_key)
        raise ConfigEntryAuthFailed(
            f"No API key configured for tenant {self.tenant_name} ({self.tenant_id})"
        )

    def get_offline_threshold_seconds(self, device: DeviceInfo) -> float:
        """Compute the offline threshold (in seconds) for a LoRaWAN device."""
        multiplier = float(
            self.config_entry.options.get(
                CONF_OFFLINE_MULTIPLIER, DEFAULT_OFFLINE_MULTIPLIER
            )
        )
        fallback_hours = float(
            self.config_entry.options.get(
                CONF_OFFLINE_FALLBACK_HOURS, DEFAULT_OFFLINE_FALLBACK_HOURS
            )
        )

        if self.data and device.device_profile_id:
            profile = self.data.profiles.get(device.device_profile_id)
            if profile and profile.uplink_interval > 0:
                return max(
                    float(MIN_OFFLINE_THRESHOLD_SECONDS),
                    float(profile.uplink_interval) * multiplier,
                )

        return max(float(MIN_OFFLINE_THRESHOLD_SECONDS), fallback_hours * 3600.0)

    def is_device_online(
        self, device: DeviceInfo, now: datetime | None = None
    ) -> bool:
        """Return True if the device has been seen within its offline threshold."""
        if device.last_seen_at is None:
            return False
        current = now or datetime.now(UTC)
        age = (current - device.last_seen_at).total_seconds()
        return age <= self.get_offline_threshold_seconds(device)

    @staticmethod
    def is_gateway_online(gateway: GatewayInfo) -> bool:
        """Return True if ChirpStack reports the gateway as ONLINE."""
        return gateway.state == "ONLINE"

    async def async_load_persisted_telemetry(self) -> None:
        """Restore cached real-time telemetry from HA Store on startup."""
        stored = await self._telemetry_store.async_load()
        if not isinstance(stored, dict):
            return
        for dev_eui, item in stored.items():
            if isinstance(item, dict) and "dev_eui" in item:
                try:
                    self._telemetry_cache[dev_eui] = DeviceTelemetry.from_dict(item)
                except (KeyError, ValueError, TypeError):
                    continue

    @callback
    def _async_schedule_telemetry_save(self) -> None:
        """Schedule debounced persistence of real-time telemetry to HA Store."""
        self._telemetry_store.async_delay_save(
            lambda: {
                eui: tel.to_dict() for eui, tel in self._telemetry_cache.items()
            },
            delay=10.0,
        )

    @callback
    def async_add_device_event_listener(
        self,
        dev_eui: str,
        listener: Callable[[str, dict[str, Any]], None],
    ) -> Callable[[], None]:
        """Register a listener for real-time events on a specific DevEUI."""
        listeners = self._event_listeners.setdefault(dev_eui, [])
        listeners.append(listener)

        @callback
        def _remove() -> None:
            if dev_eui in self._event_listeners and listener in self._event_listeners[dev_eui]:
                self._event_listeners[dev_eui].remove(listener)

        return _remove

    @callback
    def async_process_realtime_event(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        """Ingest a real-time ChirpStack event (up, join, status, location) into state."""
        if not self.data:
            return

        dev_info = payload.get("deviceInfo") or {}
        dev_eui = str(dev_info.get("devEui") or payload.get("devEui") or "")
        if not dev_eui:
            return

        now = datetime.now(UTC)
        device = self.data.devices.get(dev_eui)
        telemetry_changed = False

        if event_type == "up":
            telemetry = parse_uplink_telemetry(
                payload, existing=self._telemetry_cache.get(dev_eui)
            )
            self._telemetry_cache[dev_eui] = telemetry
            self.data.telemetry[dev_eui] = telemetry
            telemetry_changed = True
            if device is not None:
                self.data.devices[dev_eui] = replace(device, last_seen_at=now)
        elif event_type == "join":
            telemetry = self._telemetry_cache.get(dev_eui) or DeviceTelemetry(
                dev_eui=dev_eui
            )
            if payload.get("devAddr"):
                telemetry.dev_addr = str(payload["devAddr"])
            self._telemetry_cache[dev_eui] = telemetry
            self.data.telemetry[dev_eui] = telemetry
            telemetry_changed = True
            if device is not None:
                self.data.devices[dev_eui] = replace(device, last_seen_at=now)
        elif event_type == "status" and device is not None:
            margin = payload.get("margin")
            ext_pwr = payload.get("externalPowerSource")
            batt_unavailable = bool(payload.get("batteryLevelUnavailable", False))
            raw_batt = payload.get("batteryLevel")
            battery: float | None = device.battery_level
            if ext_pwr or batt_unavailable:
                battery = None
            elif isinstance(raw_batt, (int, float)) and float(raw_batt) >= 0.0:
                battery = round(float(raw_batt), 1)
            self.data.devices[dev_eui] = replace(
                device,
                last_seen_at=now,
                has_device_status=True,
                margin=int(margin) if isinstance(margin, (int, float)) else device.margin,
                external_power_source=(
                    bool(ext_pwr) if ext_pwr is not None else device.external_power_source
                ),
                battery_level=battery,
            )
        elif event_type == "location":
            loc = payload.get("location") or {}
            if (
                isinstance(loc, dict)
                and isinstance(loc.get("latitude"), (int, float))
                and isinstance(loc.get("longitude"), (int, float))
            ):
                telemetry = self._telemetry_cache.get(dev_eui) or DeviceTelemetry(
                    dev_eui=dev_eui
                )
                telemetry.latitude = float(loc["latitude"])
                telemetry.longitude = float(loc["longitude"])
                if isinstance(loc.get("altitude"), (int, float)):
                    telemetry.altitude = float(loc["altitude"])
                self._telemetry_cache[dev_eui] = telemetry
                self.data.telemetry[dev_eui] = telemetry
                telemetry_changed = True
                if device is not None:
                    self.data.devices[dev_eui] = replace(device, last_seen_at=now)

        if telemetry_changed:
            self._async_schedule_telemetry_save()

        # Notify per-device EventEntity listeners (works for up, join, status, ack, txack, log)
        for listener in list(self._event_listeners.get(dev_eui, [])):
            listener(event_type, payload)

        if event_type in ("up", "join", "status", "location"):
            self.async_set_updated_data(self.data)

    async def _fetch_profiles(
        self, profile_ids: set[str], api_key: str
    ) -> dict[str, DeviceProfileInfo]:
        """Fetch and cache device profiles referenced by discovered devices."""
        now = datetime.now(UTC)
        profiles: dict[str, DeviceProfileInfo] = {}

        for profile_id in profile_ids:
            if not profile_id:
                continue
            cached = self._profile_cache.get(profile_id)
            if cached is not None and (now - cached[1]) < PROFILE_CACHE_TTL:
                profiles[profile_id] = cached[0]
                continue

            try:
                profile = await self.client.get_device_profile(profile_id, api_key)
            except (ChirpStackPermissionError, ChirpStackNotFoundError):
                _LOGGER.debug(
                    "Unable to fetch device profile %s for tenant %s; using fallback timeout",
                    profile_id,
                    self.tenant_id,
                )
                continue
            except ChirpStackError as err:
                _LOGGER.debug("Error fetching device profile %s: %s", profile_id, err)
                continue

            self._profile_cache[profile_id] = (profile, now)
            profiles[profile_id] = profile

        return profiles

    async def _async_update_data(self) -> TenantSnapshot:
        """Poll ChirpStack for tenant applications, devices, gateways, and profiles."""
        api_key = self.api_key
        issue_id = f"tenant_auth_{self.config_entry.entry_id}_{self.subentry.subentry_id}"

        try:
            try:
                tenant = await self.client.get_tenant(self.tenant_id, api_key)
            except ChirpStackPermissionError:
                tenant = TenantInfo(tenant_id=self.tenant_id, name=self.tenant_name)

            apps_list = await self.client.list_applications(self.tenant_id, api_key)
            applications: dict[str, ApplicationInfo] = {
                app.application_id: app for app in apps_list
            }

            devices: dict[str, DeviceInfo] = {}
            profile_ids: set[str] = set()
            multicast_groups: dict[str, MulticastGroupInfo] = {}
            pending_downlinks: dict[str, int] = {}
            disabled_devices: dict[str, bool] = {}

            for app in apps_list:
                app_devices = await self.client.list_devices(app, tenant.name, api_key)
                for dev in app_devices:
                    devices[dev.dev_eui] = dev
                    if dev.device_profile_id:
                        profile_ids.add(dev.device_profile_id)
                    with contextlib.suppress(ChirpStackError):
                        queue_items = await self.client.get_queue(dev.dev_eui, api_key)
                        pending_downlinks[dev.dev_eui] = len(queue_items)
                    with contextlib.suppress(ChirpStackError):
                        disabled_devices[dev.dev_eui] = (
                            await self.client.get_device_disabled(dev.dev_eui, api_key)
                        )

                with contextlib.suppress(ChirpStackError):
                    app_mc = await self.client.list_multicast_groups(
                        app.application_id, api_key
                    )
                    for mc in app_mc:
                        multicast_groups[mc.multicast_group_id] = mc

            # Phase 4: Gateways + 24h RX/TX metrics
            gateways: dict[str, GatewayInfo] = {}
            try:
                gw_list = await self.client.list_gateways(
                    self.tenant_id, tenant.name, api_key
                )
                for gw in gw_list:
                    rx_24h: int | None = None
                    tx_24h: int | None = None
                    with contextlib.suppress(ChirpStackError):
                        rx_24h, tx_24h = await self.client.get_gateway_metrics(
                            gw.gateway_id, api_key
                        )
                    gateways[gw.gateway_id] = replace(
                        gw, rx_packets_24h=rx_24h, tx_packets_24h=tx_24h
                    )
            except ChirpStackPermissionError:
                _LOGGER.debug(
                    "API key for tenant %s does not have gateway list permission",
                    self.tenant_id,
                )

            profiles = await self._fetch_profiles(profile_ids, api_key)
        except ChirpStackAuthError as err:
            if not self.uses_tenant_api_key:
                raise ConfigEntryAuthFailed(
                    f"ChirpStack authentication failed: {err}"
                ) from err
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="tenant_auth_failed",
                translation_placeholders={
                    "tenant_name": self.tenant_name,
                    "hub_name": self.config_entry.data.get(
                        CONF_HUB_NAME, self.config_entry.title
                    ),
                },
            )
            raise UpdateFailed(
                f"Authentication failed for tenant {self.tenant_name}: {err}"
            ) from err
        except (ChirpStackConnectionError, ChirpStackError) as err:
            raise UpdateFailed(
                f"Error communicating with ChirpStack for tenant {self.tenant_name}: {err}"
            ) from err

        ir.async_delete_issue(self.hass, DOMAIN, issue_id)

        # Prune telemetry for deleted devices, retain for active devices
        self._telemetry_cache = {
            eui: tel for eui, tel in self._telemetry_cache.items() if eui in devices
        }

        self.tenant_name = tenant.name
        snapshot = TenantSnapshot(
            tenant=tenant,
            applications=applications,
            devices=devices,
            gateways=gateways,
            multicast_groups=multicast_groups,
            pending_downlinks=pending_downlinks,
            disabled_devices=disabled_devices,
            profiles=profiles,
            telemetry=dict(self._telemetry_cache),
        )
        self._sync_device_registry(snapshot)
        return snapshot

    def _sync_device_registry(self, snapshot: TenantSnapshot) -> None:
        """Ensure Hub -> Tenant -> App/Gateway -> Device hierarchy is synced in HA."""
        dev_reg = dr.async_get(self.hass)
        entry_id = self.config_entry.entry_id
        subentry_id = self.subentry.subentry_id

        hub_ident = hub_device_identifier(entry_id)
        tenant_ident = tenant_device_identifier(entry_id, snapshot.tenant.tenant_id)

        # 1. Hub device
        hub_name = self.config_entry.data.get(CONF_HUB_NAME) or self.config_entry.title
        dev_reg.async_get_or_create(
            config_entry_id=entry_id,
            identifiers={hub_ident},
            name=hub_name,
            manufacturer="ChirpStack",
            model="ChirpStack v4 Server",
            entry_type=DeviceEntryType.SERVICE,
        )

        # 2. Tenant device
        dev_reg.async_get_or_create(
            config_entry_id=entry_id,
            config_subentry_id=subentry_id,
            identifiers={tenant_ident},
            name=f"Tenant: {snapshot.tenant.name}",
            manufacturer="ChirpStack",
            model="Tenant",
            entry_type=DeviceEntryType.SERVICE,
            via_device=hub_ident,
        )

        active_identifiers: set[tuple[str, str]] = {tenant_ident}

        # 3. Application devices
        for app in snapshot.applications.values():
            app_ident = app_device_identifier(entry_id, app.application_id)
            active_identifiers.add(app_ident)
            dev_reg.async_get_or_create(
                config_entry_id=entry_id,
                config_subentry_id=subentry_id,
                identifiers={app_ident},
                name=f"App: {app.name}",
                manufacturer="ChirpStack",
                model="Application",
                entry_type=DeviceEntryType.SERVICE,
                via_device=tenant_ident,
            )

        # 4. LoRaWAN devices (ALL devices: online, offline, and never-seen)
        for dev in snapshot.devices.values():
            app_ident = app_device_identifier(entry_id, dev.application_id)
            dev_ident = lorawan_device_identifier(entry_id, dev.dev_eui)
            active_identifiers.add(dev_ident)
            dev_reg.async_get_or_create(
                config_entry_id=entry_id,
                config_subentry_id=subentry_id,
                identifiers={dev_ident},
                name=dev.name,
                manufacturer="ChirpStack",
                model=dev.device_profile_name or "LoRaWAN Device",
                serial_number=dev.dev_eui,
                via_device=app_ident,
            )

        # 5. LoRaWAN gateways (Phase 4)
        for gw in snapshot.gateways.values():
            gw_ident = gateway_device_identifier(entry_id, gw.gateway_id)
            active_identifiers.add(gw_ident)
            dev_reg.async_get_or_create(
                config_entry_id=entry_id,
                config_subentry_id=subentry_id,
                identifiers={gw_ident},
                name=gw.name,
                manufacturer="ChirpStack",
                model="LoRaWAN Gateway",
                serial_number=gw.gateway_id,
                via_device=tenant_ident,
            )

        # 6. Clean up removed applications / devices / gateways for this tenant subentry
        existing_devices = dr.async_entries_for_config_entry(dev_reg, entry_id)
        for device_entry in existing_devices:
            if subentry_id not in device_entry.config_entries_subentries.get(
                entry_id, set()
            ):
                continue
            if not (device_entry.identifiers & active_identifiers):
                dev_reg.async_remove_device(device_entry.id)
