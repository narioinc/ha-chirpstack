"""Diagnostics support for the ChirpStack integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_API_KEY, CONF_WEBHOOK_ID
from .models import HubRuntimeData

TO_REDACT = {CONF_API_KEY, CONF_WEBHOOK_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[HubRuntimeData]
) -> dict[str, Any]:
    """Return diagnostics for a ChirpStack Hub config entry."""
    runtime_data = entry.runtime_data
    tenants_diag: dict[str, Any] = {}

    for subentry_id, coordinator in runtime_data.coordinators.items():
        snap = coordinator.data
        tenants_diag[subentry_id] = {
            "tenant_id": coordinator.tenant_id,
            "tenant_name": coordinator.tenant_name,
            "uses_tenant_api_key": coordinator.uses_tenant_api_key,
            "last_update_success": coordinator.last_update_success,
            "applications_count": len(snap.applications) if snap else 0,
            "devices_count": len(snap.devices) if snap else 0,
            "gateways_count": len(snap.gateways) if snap else 0,
            "devices": [
                {
                    "dev_eui": dev.dev_eui,
                    "name": dev.name,
                    "application_name": dev.application_name,
                    "device_profile_name": dev.device_profile_name,
                    "online": coordinator.is_device_online(dev),
                    "last_seen_at": dev.last_seen_at.isoformat()
                    if dev.last_seen_at
                    else None,
                    "battery_level": dev.battery_level,
                    "margin": dev.margin,
                    "external_power_source": dev.external_power_source,
                    "decoded_keys": list(snap.telemetry[dev.dev_eui].decoded_values.keys())
                    if snap and dev.dev_eui in snap.telemetry
                    else [],
                }
                for dev in (snap.devices.values() if snap else [])
            ],
            "gateways": [
                {
                    "gateway_id": gw.gateway_id,
                    "name": gw.name,
                    "state": gw.state,
                    "last_seen_at": gw.last_seen_at.isoformat()
                    if gw.last_seen_at
                    else None,
                }
                for gw in (snap.gateways.values() if snap else [])
            ],
        }

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "subentries": {
            sub_id: {
                "title": sub.title,
                "subentry_type": sub.subentry_type,
                "unique_id": sub.unique_id,
                "data": async_redact_data(dict(sub.data), TO_REDACT),
            }
            for sub_id, sub in entry.subentries.items()
        },
        "tenants": tenants_diag,
    }
