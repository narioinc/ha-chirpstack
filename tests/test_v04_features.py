"""Tests for v0.4.0 features: HTTP auto-setup, RF packet loss, switch, presets, and payload filters."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.chirpstack.const import (
    ATTR_HA_BASE_URL,
    AUTH_MODE_GLOBAL,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_DOWNLINK_PRESETS,
    CONF_HOST,
    CONF_HUB_NAME,
    CONF_IGNORED_PAYLOAD_KEYS,
    CONF_PAYLOAD_UNIT_OVERRIDES,
    CONF_PORT,
    CONF_TENANTS,
    CONF_USE_TLS,
    CONF_VERIFY_SSL,
    DOMAIN,
    SERVICE_SETUP_HTTP_INTEGRATION,
)
from custom_components.chirpstack.telemetry import dispatch_chirpstack_event


async def _setup_hub(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-v04.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "V04 Hub",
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
async def test_rf_packet_loss_hub_connectivity_and_switch(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify packet loss from fCnt gaps, DR/frequency, Hub connectivity, and enabled switch."""
    entry = await _setup_hub(hass)
    ent_reg = er.async_get(hass)

    # Hub connectivity binary sensor
    hub_conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_hub_connectivity"
    )
    assert hub_conn_id and hass.states.get(hub_conn_id).state == STATE_ON

    # Send two uplinks with a gap of 2 missed frames (fCnt 10 -> 13: 2 missed out of 4 total = 50%)
    base_dev = {
        "tenantId": "525493f7-9928-43cf-9725-ed71992d4531",
        "applicationId": "app-1111",
        "devEui": "0102030405060708",
    }
    dispatch_chirpstack_event(
        hass,
        entry,
        "up",
        {"deviceInfo": base_dev, "fCnt": 10, "dr": 5, "txInfo": {"frequency": 868100000}},
    )
    dispatch_chirpstack_event(
        hass,
        entry,
        "up",
        {"deviceInfo": base_dev, "fCnt": 13, "dr": 4, "txInfo": {"frequency": 868300000}},
    )
    await hass.async_block_till_done()

    dr_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_dr"
    )
    freq_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_frequency"
    )
    loss_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_packet_loss"
    )
    assert hass.states.get(dr_id).state == "4"
    assert float(hass.states.get(freq_id).state) == 868.3
    assert float(hass.states.get(loss_id).state) == 50.0
    assert hass.states.get(loss_id).attributes["missed_frames"] == 2

    # Toggle per-device enabled switch off -> calls set_device_disabled(is_disabled=True)
    sw_id = ent_reg.async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_0102030405060708_enabled"
    )
    assert sw_id and hass.states.get(sw_id).state == STATE_ON
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": sw_id}, blocking=True
    )
    assert hass.states.get(sw_id).state == STATE_OFF
    mock_chirpstack_client.set_device_disabled.assert_awaited_once_with(
        "0102030405060708", is_disabled=True, api_key="global-key"
    )


@pytest.mark.asyncio
async def test_setup_http_integration_service(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify chirpstack.setup_http_integration configures all hub applications."""
    entry = await _setup_hub(hass)
    resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_SETUP_HTTP_INTEGRATION,
        {ATTR_HA_BASE_URL: "http://192.168.68.10:8123"},
        blocking=True,
        return_response=True,
    )
    apps = resp["configured_applications"]
    assert len(apps) == 2
    expected_url = f"http://192.168.68.10:8123/api/webhook/{entry.runtime_data.webhook_id}"
    assert all(a["endpoint_url"] == expected_url for a in apps)
    assert mock_chirpstack_client.configure_http_integration.await_count == 2


@pytest.mark.asyncio
async def test_payload_filtering_unit_overrides_and_downlink_presets(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify ignored payload keys, custom unit overrides, and preset buttons."""
    entry = await _setup_hub(hass)

    # Configure options and reload
    opt_res = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        opt_res["flow_id"],
        {
            CONF_IGNORED_PAYLOAD_KEYS: "noisy_field",
            CONF_PAYLOAD_UNIT_OVERRIDES: "soil_ec=µS/cm",
            CONF_DOWNLINK_PRESETS: "Reboot Node:2:01ff",
        },
    )
    await hass.async_block_till_done()

    dispatch_chirpstack_event(
        hass,
        entry,
        "up",
        {
            "deviceInfo": {
                "tenantId": "525493f7-9928-43cf-9725-ed71992d4531",
                "applicationId": "app-1111",
                "devEui": "0102030405060708",
            },
            "fCnt": 1,
            "object": {"noisy_field": 999, "soil_ec": 420},
        },
    )
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    assert (
        ent_reg.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_payload_noisy_field"
        )
        is None
    )
    ec_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_payload_soil_ec"
    )
    assert ec_id and hass.states.get(ec_id).attributes["unit_of_measurement"] in (
        "µS/cm",
        "μS/cm",
    )

    # Press custom downlink preset button
    preset_btn_id = ent_reg.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_0102030405060708_preset_reboot_node"
    )
    assert preset_btn_id is not None
    await hass.services.async_call(
        "button", "press", {"entity_id": preset_btn_id}, blocking=True
    )
    mock_chirpstack_client.enqueue_downlink.assert_awaited_once_with(
        dev_eui="0102030405060708",
        f_port=2,
        api_key="global-key",
        data=b"\x01\xff",
    )
