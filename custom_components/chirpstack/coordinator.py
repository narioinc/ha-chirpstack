"""DataUpdateCoordinator for a ChirpStack tenant subentry."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceEntryType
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
)
from .models import (
    ApplicationInfo,
    DeviceInfo,
    DeviceProfileInfo,
    TenantInfo,
    TenantSnapshot,
)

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


class ChirpStackTenantCoordinator(DataUpdateCoordinator[TenantSnapshot]):
    """Coordinator managing polling and registry sync for one ChirpStack tenant."""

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
        """Poll ChirpStack for tenant applications, devices, and profiles."""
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
            for app in apps_list:
                app_devices = await self.client.list_devices(app, tenant.name, api_key)
                for dev in app_devices:
                    devices[dev.dev_eui] = dev
                    if dev.device_profile_id:
                        profile_ids.add(dev.device_profile_id)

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

        # Clear any previous tenant auth repair issue on success
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)

        self.tenant_name = tenant.name
        snapshot = TenantSnapshot(
            tenant=tenant,
            applications=applications,
            devices=devices,
            profiles=profiles,
        )
        self._sync_device_registry(snapshot)
        return snapshot

    def _sync_device_registry(self, snapshot: TenantSnapshot) -> None:
        """Ensure Hub -> Tenant -> Application -> Device hierarchy is synced in HA."""
        dev_reg = dr.async_get(self.hass)
        entry_id = self.config_entry.entry_id
        subentry_id = self.subentry.subentry_id

        hub_ident = hub_device_identifier(entry_id)
        tenant_ident = tenant_device_identifier(entry_id, snapshot.tenant.tenant_id)

        # 1. Hub device (owned by parent ConfigEntry)
        hub_name = self.config_entry.data.get(CONF_HUB_NAME) or self.config_entry.title
        dev_reg.async_get_or_create(
            config_entry_id=entry_id,
            identifiers={hub_ident},
            name=hub_name,
            manufacturer="ChirpStack",
            model="ChirpStack v4 Server",
            entry_type=DeviceEntryType.SERVICE,
        )

        # 2. Tenant device (owned by Tenant Subentry)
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

        # 5. Clean up removed applications / devices for this tenant subentry
        existing_devices = dr.async_entries_for_config_entry(dev_reg, entry_id)
        for device_entry in existing_devices:
            if subentry_id not in device_entry.config_entries_subentries.get(
                entry_id, set()
            ):
                continue
            if not (device_entry.identifiers & active_identifiers):
                dev_reg.async_remove_device(device_entry.id)
