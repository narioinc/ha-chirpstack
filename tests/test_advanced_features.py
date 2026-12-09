"""Tests for v0.3.0 features: persistence, unit inference, events, triggers, metrics, multicast & management."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.chirpstack.const import (
    ATTR_DEV_EUI,
    ATTR_ENABLED,
    ATTR_F_PORT,
    ATTR_MULTICAST_GROUP_ID,
    ATTR_PAYLOAD_HEX,
    AUTH_MODE_GLOBAL,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_HOST,
    CONF_HUB_NAME,
    CONF_PORT,
    CONF_TENANTS,
    CONF_USE_TLS,
    CONF_VERIFY_SSL,
    DOMAIN,
    SERVICE_ENQUEUE_MULTICAST_DOWNLINK,
    SERVICE_RESET_FRAME_COUNTERS,
    SERVICE_SET_DEVICE_ENABLED,
)
from custom_components.chirpstack.coordinator import lorawan_device_identifier
from custom_components.chirpstack.device_trigger import async_get_triggers
from custom_components.chirpstack.telemetry import dispatch_chirpstack_event


async def _setup_hub(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-adv.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Advanced Hub",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "global-key"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TENANTS: ["525493f7-9928-43cf-9725-ed71992d4531"]},
    )
    await hass.async_block_till_done()
    return result["result"]


@pytest.mark.asyncio
async def test_unit_inference_diagnostic_classification_best_gateway_and_event_entity(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify battery_v -> V, battery_pct -> %, diagnostic metadata, best_gateway, and EventEntity."""
    entry = await _setup_hub(hass)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    uplink_payload = {
        "deviceInfo": {
            "tenantId": "525493f7-9928-43cf-9725-ed71992d4531",
            "applicationId": "app-1111",
            "devEui": "0102030405060708",
            "deviceName": "Kitchen Temp",
        },
        "fCnt": 91,
        "fPort": 1,
        "dr": 5,
        "txInfo": {"frequency": 868100000},
        "rxInfo": [
            {"gatewayId": "gw-weak", "rssi": -105, "snr": 2.0},
            {"gatewayId": "aabbccddeeff0011", "rssi": -87, "snr": 13.2},
        ],
        "object": {
            "battery_v": 4.08,
            "battery_pct": 89,
            "protocol_version": 1,
            "event": "latched",
        },
    }

    dispatch_chirpstack_event(hass, entry, "up", uplink_payload)
    await hass.async_block_till_done()

    # 1. battery_v -> V (voltage), battery_pct -> % (battery), protocol_version -> diagnostic
    bv_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_payload_battery_v"
    )
    bp_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_payload_battery_pct"
    )
    pv_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_payload_protocol_version"
    )
    assert hass.states.get(bv_id).attributes["unit_of_measurement"] == "V"
    assert hass.states.get(bv_id).attributes["device_class"] == "voltage"
    assert hass.states.get(bp_id).attributes["unit_of_measurement"] == "%"
    assert hass.states.get(bp_id).attributes["device_class"] == "battery"
    assert ent_reg.async_get(pv_id).entity_category == EntityCategory.DIAGNOSTIC

    # 2. Best gateway & pending downlinks sensors
    gw_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_best_gateway"
    )
    assert hass.states.get(gw_id).state == "aabbccddeeff0011"
    assert hass.states.get(gw_id).attributes["gateway_count"] == 2

    pending_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_pending_downlinks"
    )
    assert hass.states.get(pending_id).state == "1"

    # 3. Gateway 24h RX/TX metrics sensors
    rx_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_gw_aabbccddeeff0011_rx_packets_24h"
    )
    tx_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_gw_aabbccddeeff0011_tx_packets_24h"
    )
    assert hass.states.get(rx_id).state == "1250"
    assert hass.states.get(tx_id).state == "48"

    # 4. EventEntity triggered with uplink & decoded_event
    ev_id = ent_reg.async_get_entity_id(
        "event", DOMAIN, f"{entry.entry_id}_0102030405060708_event"
    )
    ev_state = hass.states.get(ev_id)
    assert ev_state is not None
    assert ev_state.attributes["event_type"] == "uplink"
    assert ev_state.attributes["decoded_event"] == "latched"

    # 5. Device triggers exposed for LoRaWAN device
    dev_entry = dev_reg.async_get_device(
        identifiers={lorawan_device_identifier(entry.entry_id, "0102030405060708")}
    )
    triggers = await async_get_triggers(hass, dev_entry.id)
    trigger_types = {t["type"] for t in triggers}
    assert trigger_types == {"uplink_received", "device_joined", "status_received"}


@pytest.mark.asyncio
async def test_multicast_and_device_management_services(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify multicast downlink, set_device_enabled, and reset_frame_counters services."""
    await _setup_hub(hass)

    mc_resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_ENQUEUE_MULTICAST_DOWNLINK,
        {
            ATTR_MULTICAST_GROUP_ID: "mc-group-1",
            ATTR_F_PORT: 5,
            ATTR_PAYLOAD_HEX: "deadbeef",
        },
        blocking=True,
        return_response=True,
    )
    assert mc_resp["f_cnt"] == "7"
    mock_chirpstack_client.enqueue_multicast_downlink.assert_awaited_once_with(
        multicast_group_id="mc-group-1",
        f_port=5,
        data=b"\xde\xad\xbe\xef",
        api_key="global-key",
    )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_DEVICE_ENABLED,
        {ATTR_DEV_EUI: "0102030405060708", ATTR_ENABLED: False},
        blocking=True,
    )
    mock_chirpstack_client.set_device_disabled.assert_awaited_once_with(
        "0102030405060708", is_disabled=True, api_key="global-key"
    )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_RESET_FRAME_COUNTERS,
        {ATTR_DEV_EUI: "0102030405060708"},
        blocking=True,
    )
    mock_chirpstack_client.reset_frame_counters.assert_awaited_once_with(
        "0102030405060708", "global-key"
    )
