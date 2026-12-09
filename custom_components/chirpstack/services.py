"""Home Assistant service handlers for ChirpStack downlinks, multicast & management."""

from __future__ import annotations

import base64
import logging
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .api import ChirpStackError
from .const import (
    ATTR_APPLICATION_ID,
    ATTR_CONFIRMED,
    ATTR_DEV_EUI,
    ATTR_DEVICE_ID,
    ATTR_ENABLED,
    ATTR_ENTRY_ID,
    ATTR_F_PORT,
    ATTR_HA_BASE_URL,
    ATTR_JSON_OBJECT,
    ATTR_MULTICAST_GROUP_ID,
    ATTR_PAYLOAD_BASE64,
    ATTR_PAYLOAD_HEX,
    DOMAIN,
    SERVICE_ENQUEUE_DOWNLINK,
    SERVICE_ENQUEUE_MULTICAST_DOWNLINK,
    SERVICE_FLUSH_QUEUE,
    SERVICE_RESET_FRAME_COUNTERS,
    SERVICE_SET_DEVICE_ENABLED,
    SERVICE_SETUP_HTTP_INTEGRATION,
)
from .coordinator import ChirpStackTenantCoordinator

_LOGGER = logging.getLogger(__name__)

ENQUEUE_DOWNLINK_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEV_EUI): cv.string,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
        vol.Required(ATTR_F_PORT, default=1): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=223)
        ),
        vol.Optional(ATTR_CONFIRMED, default=False): cv.boolean,
        vol.Optional(ATTR_PAYLOAD_HEX): cv.string,
        vol.Optional(ATTR_PAYLOAD_BASE64): cv.string,
        vol.Optional(ATTR_JSON_OBJECT): dict,
    }
)

FLUSH_QUEUE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEV_EUI): cv.string,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

ENQUEUE_MULTICAST_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_MULTICAST_GROUP_ID): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
        vol.Required(ATTR_F_PORT, default=1): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=223)
        ),
        vol.Optional(ATTR_PAYLOAD_HEX): cv.string,
        vol.Optional(ATTR_PAYLOAD_BASE64): cv.string,
    }
)

SET_DEVICE_ENABLED_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEV_EUI): cv.string,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
        vol.Required(ATTR_ENABLED): cv.boolean,
    }
)

RESET_FRAME_COUNTERS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEV_EUI): cv.string,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

SETUP_HTTP_INTEGRATION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_APPLICATION_ID): cv.string,
        vol.Optional(ATTR_HA_BASE_URL): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

_ALL_SERVICES = (
    SERVICE_ENQUEUE_DOWNLINK,
    SERVICE_FLUSH_QUEUE,
    SERVICE_ENQUEUE_MULTICAST_DOWNLINK,
    SERVICE_SET_DEVICE_ENABLED,
    SERVICE_RESET_FRAME_COUNTERS,
    SERVICE_SETUP_HTTP_INTEGRATION,
)


def _resolve_target_device(
    hass: HomeAssistant,
    dev_eui: str | None,
    device_id: str | None,
    entry_id: str | None,
) -> tuple[ChirpStackTenantCoordinator, str]:
    """Resolve (coordinator, dev_eui) from either dev_eui or HA device_id."""
    resolved_eui = (dev_eui or "").strip()
    resolved_entry_id = (entry_id or "").strip() or None

    if device_id:
        dev_reg = dr.async_get(hass)
        device_entry = dev_reg.async_get(device_id)
        if device_entry is None:
            raise ServiceValidationError(f"Unknown Home Assistant device_id: {device_id}")
        if device_entry.serial_number:
            resolved_eui = device_entry.serial_number
        if not resolved_entry_id and device_entry.config_entries:
            for cid in device_entry.config_entries:
                entry = hass.config_entries.async_get_entry(cid)
                if entry and entry.domain == DOMAIN:
                    resolved_entry_id = cid
                    break

    if not resolved_eui:
        raise ServiceValidationError(
            "Either 'dev_eui' or 'device_id' must be provided."
        )

    for entry in hass.config_entries.async_entries(DOMAIN):
        if resolved_entry_id and entry.entry_id != resolved_entry_id:
            continue
        runtime_data = getattr(entry, "runtime_data", None)
        if not runtime_data:
            continue
        for coordinator in runtime_data.coordinators.values():
            if coordinator.data and resolved_eui in coordinator.data.devices:
                return coordinator, resolved_eui

    raise ServiceValidationError(
        f"ChirpStack device with DevEUI '{resolved_eui}' was not found on any active hub."
    )


def _resolve_multicast_group(
    hass: HomeAssistant,
    multicast_group_id: str,
    entry_id: str | None,
) -> ChirpStackTenantCoordinator:
    """Resolve the coordinator owning a ChirpStack multicast group."""
    target_id = multicast_group_id.strip()
    resolved_entry_id = (entry_id or "").strip() or None
    fallback: ChirpStackTenantCoordinator | None = None

    for entry in hass.config_entries.async_entries(DOMAIN):
        if resolved_entry_id and entry.entry_id != resolved_entry_id:
            continue
        runtime_data = getattr(entry, "runtime_data", None)
        if not runtime_data:
            continue
        for coordinator in runtime_data.coordinators.values():
            if fallback is None:
                fallback = coordinator
            if coordinator.data and target_id in coordinator.data.multicast_groups:
                return coordinator

    if fallback is not None and resolved_entry_id is not None:
        return fallback

    raise ServiceValidationError(
        f"ChirpStack multicast group '{target_id}' was not found on any active hub."
    )


def _decode_downlink_payload(
    data: dict[str, Any],
    *,
    allow_json: bool = True,
) -> tuple[bytes, dict[str, Any] | None]:
    """Decode payload_hex, payload_base64, or json_object from service call data."""
    payload_hex = data.get(ATTR_PAYLOAD_HEX)
    payload_b64 = data.get(ATTR_PAYLOAD_BASE64)
    json_obj = data.get(ATTR_JSON_OBJECT) if allow_json else None

    provided = sum(1 for item in (payload_hex, payload_b64, json_obj) if item is not None)
    if provided == 0:
        opts = "'payload_hex', 'payload_base64', or 'json_object'" if allow_json else "'payload_hex' or 'payload_base64'"
        raise ServiceValidationError(f"Provide one of {opts}.")
    if provided > 1:
        opts = "'payload_hex', 'payload_base64', or 'json_object'" if allow_json else "'payload_hex' or 'payload_base64'"
        raise ServiceValidationError(f"Provide only one of {opts}.")

    if json_obj is not None:
        return b"", dict(json_obj)

    if payload_hex is not None:
        cleaned = str(payload_hex).replace(" ", "").removeprefix("0x")
        try:
            return bytes.fromhex(cleaned), None
        except ValueError as err:
            raise ServiceValidationError(f"Invalid hex payload: {err}") from err

    try:
        return base64.b64decode(str(payload_b64), validate=True), None
    except ValueError as err:
        raise ServiceValidationError(f"Invalid base64 payload: {err}") from err


async def async_register_services(hass: HomeAssistant) -> None:
    """Register ChirpStack domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_ENQUEUE_DOWNLINK):
        return

    async def _handle_enqueue_downlink(call: ServiceCall) -> ServiceResponse:
        coordinator, dev_eui = _resolve_target_device(
            hass,
            call.data.get(ATTR_DEV_EUI),
            call.data.get(ATTR_DEVICE_ID),
            call.data.get(ATTR_ENTRY_ID),
        )
        raw_bytes, json_obj = _decode_downlink_payload(dict(call.data))
        f_port = int(call.data[ATTR_F_PORT])
        confirmed = bool(call.data.get(ATTR_CONFIRMED, False))

        try:
            item_id = await coordinator.client.enqueue_downlink(
                dev_eui=dev_eui,
                f_port=f_port,
                api_key=coordinator.api_key,
                data=raw_bytes,
                confirmed=confirmed,
                json_object=json_obj,
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to enqueue downlink for {dev_eui}: {err}"
            ) from err

        return {
            "id": item_id,
            "dev_eui": dev_eui,
            "f_port": f_port,
            "confirmed": confirmed,
        }

    async def _handle_flush_queue(call: ServiceCall) -> None:
        coordinator, dev_eui = _resolve_target_device(
            hass,
            call.data.get(ATTR_DEV_EUI),
            call.data.get(ATTR_DEVICE_ID),
            call.data.get(ATTR_ENTRY_ID),
        )
        try:
            await coordinator.client.flush_queue(dev_eui, coordinator.api_key)
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to flush downlink queue for {dev_eui}: {err}"
            ) from err

    async def _handle_enqueue_multicast(call: ServiceCall) -> ServiceResponse:
        group_id = str(call.data[ATTR_MULTICAST_GROUP_ID]).strip()
        coordinator = _resolve_multicast_group(
            hass, group_id, call.data.get(ATTR_ENTRY_ID)
        )
        raw_bytes, _ = _decode_downlink_payload(dict(call.data), allow_json=False)
        f_port = int(call.data[ATTR_F_PORT])
        try:
            f_cnt = await coordinator.client.enqueue_multicast_downlink(
                multicast_group_id=group_id,
                f_port=f_port,
                data=raw_bytes,
                api_key=coordinator.api_key,
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to enqueue multicast downlink for {group_id}: {err}"
            ) from err

        return {
            "multicast_group_id": group_id,
            "f_port": f_port,
            "f_cnt": f_cnt,
        }

    async def _handle_set_device_enabled(call: ServiceCall) -> None:
        coordinator, dev_eui = _resolve_target_device(
            hass,
            call.data.get(ATTR_DEV_EUI),
            call.data.get(ATTR_DEVICE_ID),
            call.data.get(ATTR_ENTRY_ID),
        )
        enabled = bool(call.data[ATTR_ENABLED])
        try:
            await coordinator.client.set_device_disabled(
                dev_eui, is_disabled=not enabled, api_key=coordinator.api_key
            )
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to update enabled state for {dev_eui}: {err}"
            ) from err

    async def _handle_reset_frame_counters(call: ServiceCall) -> None:
        coordinator, dev_eui = _resolve_target_device(
            hass,
            call.data.get(ATTR_DEV_EUI),
            call.data.get(ATTR_DEVICE_ID),
            call.data.get(ATTR_ENTRY_ID),
        )
        try:
            await coordinator.client.reset_frame_counters(dev_eui, coordinator.api_key)
        except ChirpStackError as err:
            raise HomeAssistantError(
                f"Failed to reset frame counters for {dev_eui}: {err}"
            ) from err

    async def _handle_setup_http_integration(call: ServiceCall) -> ServiceResponse:
        target_app_id = (call.data.get(ATTR_APPLICATION_ID) or "").strip() or None
        target_entry_id = (call.data.get(ATTR_ENTRY_ID) or "").strip() or None
        base_url = (call.data.get(ATTR_HA_BASE_URL) or "").strip().rstrip("/")
        if not base_url:
            try:
                base_url = get_url(hass, allow_internal=True).rstrip("/")
            except NoURLAvailableError as err:
                raise ServiceValidationError(
                    "Could not determine Home Assistant base URL; pass 'ha_base_url' explicitly."
                ) from err

        configured: list[dict[str, str]] = []
        for entry in hass.config_entries.async_entries(DOMAIN):
            if target_entry_id and entry.entry_id != target_entry_id:
                continue
            runtime_data = getattr(entry, "runtime_data", None)
            if not runtime_data or not runtime_data.webhook_id:
                continue
            endpoint_url = f"{base_url}/api/webhook/{runtime_data.webhook_id}"

            for coordinator in runtime_data.coordinators.values():
                if not coordinator.data:
                    continue
                for app_id, app in coordinator.data.applications.items():
                    if target_app_id and app_id != target_app_id:
                        continue
                    try:
                        action = await coordinator.client.configure_http_integration(
                            application_id=app_id,
                            endpoint_url=endpoint_url,
                            api_key=coordinator.api_key,
                        )
                    except ChirpStackError as err:
                        raise HomeAssistantError(
                            f"Failed to configure HTTP integration for app {app.name} ({app_id}): {err}"
                        ) from err
                    configured.append(
                        {
                            "application_id": app_id,
                            "application_name": app.name,
                            "status": action,
                            "endpoint_url": endpoint_url,
                        }
                    )

        if not configured:
            raise ServiceValidationError(
                "No matching ChirpStack applications were found to configure."
            )

        return {"configured_applications": configured}

    hass.services.async_register(
        DOMAIN,
        SERVICE_ENQUEUE_DOWNLINK,
        _handle_enqueue_downlink,
        schema=ENQUEUE_DOWNLINK_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_FLUSH_QUEUE,
        _handle_flush_queue,
        schema=FLUSH_QUEUE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ENQUEUE_MULTICAST_DOWNLINK,
        _handle_enqueue_multicast,
        schema=ENQUEUE_MULTICAST_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_DEVICE_ENABLED,
        _handle_set_device_enabled,
        schema=SET_DEVICE_ENABLED_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_FRAME_COUNTERS,
        _handle_reset_frame_counters,
        schema=RESET_FRAME_COUNTERS_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SETUP_HTTP_INTEGRATION,
        _handle_setup_http_integration,
        schema=SETUP_HTTP_INTEGRATION_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )


def async_unregister_services_if_unused(hass: HomeAssistant) -> None:
    """Unregister ChirpStack services when the last hub is unloaded."""
    loaded_entries = [
        e for e in hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None)
    ]
    if not loaded_entries:
        for svc in _ALL_SERVICES:
            hass.services.async_remove(DOMAIN, svc)
