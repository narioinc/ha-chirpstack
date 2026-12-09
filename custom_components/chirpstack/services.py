"""Home Assistant service handlers for ChirpStack downlink control (Phase 3)."""

from __future__ import annotations

import base64
import logging
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .api import ChirpStackError
from .const import (
    ATTR_CONFIRMED,
    ATTR_DEV_EUI,
    ATTR_DEVICE_ID,
    ATTR_ENTRY_ID,
    ATTR_F_PORT,
    ATTR_JSON_OBJECT,
    ATTR_PAYLOAD_BASE64,
    ATTR_PAYLOAD_HEX,
    DOMAIN,
    SERVICE_ENQUEUE_DOWNLINK,
    SERVICE_FLUSH_QUEUE,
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


def _decode_downlink_payload(
    data: dict[str, Any],
) -> tuple[bytes, dict[str, Any] | None]:
    """Decode payload_hex, payload_base64, or json_object from service call data."""
    payload_hex = data.get(ATTR_PAYLOAD_HEX)
    payload_b64 = data.get(ATTR_PAYLOAD_BASE64)
    json_obj = data.get(ATTR_JSON_OBJECT)

    provided = sum(1 for item in (payload_hex, payload_b64, json_obj) if item is not None)
    if provided == 0:
        raise ServiceValidationError(
            "Provide one of 'payload_hex', 'payload_base64', or 'json_object'."
        )
    if provided > 1:
        raise ServiceValidationError(
            "Provide only one of 'payload_hex', 'payload_base64', or 'json_object'."
        )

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


def async_unregister_services_if_unused(hass: HomeAssistant) -> None:
    """Unregister ChirpStack services when the last hub is unloaded."""
    loaded_entries = [
        e for e in hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None)
    ]
    if not loaded_entries:
        hass.services.async_remove(DOMAIN, SERVICE_ENQUEUE_DOWNLINK)
        hass.services.async_remove(DOMAIN, SERVICE_FLUSH_QUEUE)
