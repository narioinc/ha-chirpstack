"""Device triggers for ChirpStack LoRaWAN devices."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event as event_trigger
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    EVENT_CHIRPSTACK_JOIN,
    EVENT_CHIRPSTACK_STATUS,
    EVENT_CHIRPSTACK_UPLINK,
)

TRIGGER_UPLINK = "uplink_received"
TRIGGER_JOIN = "device_joined"
TRIGGER_STATUS = "status_received"

TRIGGER_TYPES: dict[str, str] = {
    TRIGGER_UPLINK: EVENT_CHIRPSTACK_UPLINK,
    TRIGGER_JOIN: EVENT_CHIRPSTACK_JOIN,
    TRIGGER_STATUS: EVENT_CHIRPSTACK_STATUS,
}

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
    }
)


async def async_get_triggers(
    hass: HomeAssistant, device_id: str
) -> list[dict[str, Any]]:
    """Return device triggers available for a ChirpStack LoRaWAN device."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(device_id)
    if device is None or not device.serial_number:
        return []

    # Only attach triggers to LoRaWAN devices (not Hub/Tenant/App/Gateway)
    is_lorawan_device = any(
        ident[0] == DOMAIN and ident[1].startswith("device_")
        for ident in device.identifiers
    )
    if not is_lorawan_device:
        return []

    return [
        {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: device_id,
            CONF_TYPE: trigger_type,
        }
        for trigger_type in TRIGGER_TYPES
    ]


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach a device trigger to the corresponding ChirpStack HA event."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(config[CONF_DEVICE_ID])
    dev_eui = device.serial_number if device else ""

    event_config = event_trigger.TRIGGER_SCHEMA(
        {
            event_trigger.CONF_PLATFORM: "event",
            event_trigger.CONF_EVENT_TYPE: TRIGGER_TYPES[config[CONF_TYPE]],
            event_trigger.CONF_EVENT_DATA: {"dev_eui": dev_eui},
        }
    )
    return await event_trigger.async_attach_trigger(
        hass, event_config, action, trigger_info, platform_type="device"
    )
