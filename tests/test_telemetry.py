"""Tests for Phase 2 real-time telemetry, decoded payload sensors, GPS, and events."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_ON
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.chirpstack.const import (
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
    EVENT_CHIRPSTACK_JOIN,
    EVENT_CHIRPSTACK_UPLINK,
)
from custom_components.chirpstack.telemetry import dispatch_chirpstack_event


@pytest.mark.asyncio
async def test_uplink_creates_decoded_sensors_binary_sensors_gps_and_fires_event(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify real-time uplink dynamically creates sensors, binary sensors, GPS tracker, and fires event."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-tel.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Telemetry Hub",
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
    entry = result["result"]

    uplink_events: list[Event] = []
    join_events: list[Event] = []
    hass.bus.async_listen(EVENT_CHIRPSTACK_UPLINK, uplink_events.append)
    hass.bus.async_listen(EVENT_CHIRPSTACK_JOIN, join_events.append)

    # Simulate a ChirpStack v4 uplink for the previously "never-seen" device!
    uplink_payload = {
        "deviceInfo": {
            "tenantId": "525493f7-9928-43cf-9725-ed71992d4531",
            "tenantName": "Primary Tenant",
            "applicationId": "app-1111",
            "applicationName": "Smart Sensors",
            "devEui": "2122232425262728",
            "deviceName": "New Provisioned Node",
        },
        "fCnt": 42,
        "fPort": 1,
        "dr": 5,
        "txInfo": {"frequency": 868100000},
        "rxInfo": [
            {"rssi": -88, "snr": 7.5},
            {"rssi": -72, "snr": 10.2},
        ],
        "object": {
            "temperature": 24.6,
            "humidity": 58,
            "door_open": True,
            "gps": {"latitude": 12.9716, "longitude": 77.5946},
        },
    }

    routed = dispatch_chirpstack_event(hass, entry, "up", uplink_payload)
    await hass.async_block_till_done()
    assert routed is True

    ent_reg = er.async_get(hass)

    # Device immediately transitioned from offline to online!
    conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_connectivity"
    )
    assert hass.states.get(conn_id).state == STATE_ON

    # RF diagnostics updated (best RSSI=-72, best SNR=10.2, fCnt=42)
    rssi_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_rssi"
    )
    snr_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_snr"
    )
    fcnt_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_f_cnt"
    )
    assert float(hass.states.get(rssi_id).state) == -72.0
    assert float(hass.states.get(snr_id).state) == 10.2
    assert hass.states.get(fcnt_id).state == "42"

    # Dynamic decoded payload sensors created with inferred units & device classes
    temp_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_payload_temperature"
    )
    hum_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_payload_humidity"
    )
    door_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_payload_door_open"
    )
    gps_id = ent_reg.async_get_entity_id(
        "device_tracker", DOMAIN, f"{entry.entry_id}_2122232425262728_location"
    )

    assert temp_id and float(hass.states.get(temp_id).state) == 24.6
    assert hass.states.get(temp_id).attributes["device_class"] == "temperature"
    assert hum_id and float(hass.states.get(hum_id).state) == 58.0
    assert door_id and hass.states.get(door_id).state == STATE_ON
    assert gps_id is not None
    assert hass.states.get(gps_id).attributes["latitude"] == 12.9716
    assert hass.states.get(gps_id).attributes["longitude"] == 77.5946

    # HA event fired
    assert len(uplink_events) == 1
    assert uplink_events[0].data["dev_eui"] == "2122232425262728"
    assert uplink_events[0].data["f_cnt"] == 42

    # Simulate join event
    dispatch_chirpstack_event(
        hass,
        entry,
        "join",
        {
            "deviceInfo": uplink_payload["deviceInfo"],
            "devAddr": "01020304",
        },
    )
    await hass.async_block_till_done()
    assert len(join_events) == 1
    assert join_events[0].data["dev_addr"] == "01020304"
