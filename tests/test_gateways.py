"""Tests for Phase 4 ChirpStack Gateways and network health entities."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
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
)
from custom_components.chirpstack.coordinator import (
    gateway_device_identifier,
    tenant_device_identifier,
)


@pytest.mark.asyncio
async def test_gateways_online_offline_and_location_tracker(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify gateways register under Tenant with connectivity, last_seen, and tracker."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-gw.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Gateway Hub",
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

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    tenant_dev = dev_reg.async_get_device(
        identifiers={
            tenant_device_identifier(
                entry.entry_id, "525493f7-9928-43cf-9725-ed71992d4531"
            )
        }
    )
    gw_online = dev_reg.async_get_device(
        identifiers={gateway_device_identifier(entry.entry_id, "aabbccddeeff0011")}
    )
    gw_offline = dev_reg.async_get_device(
        identifiers={gateway_device_identifier(entry.entry_id, "1100ffeeddccbbaa")}
    )

    assert gw_online is not None and gw_online.via_device_id == tenant_dev.id
    assert gw_offline is not None and gw_offline.via_device_id == tenant_dev.id

    gw_on_conn = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_gw_aabbccddeeff0011_connectivity"
    )
    gw_off_conn = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_gw_1100ffeeddccbbaa_connectivity"
    )
    assert hass.states.get(gw_on_conn).state == STATE_ON
    assert hass.states.get(gw_off_conn).state == STATE_OFF

    # Located gateway gets a device_tracker; unlocated gateway does not
    gw_on_loc = ent_reg.async_get_entity_id(
        "device_tracker", DOMAIN, f"{entry.entry_id}_gw_aabbccddeeff0011_location"
    )
    gw_off_loc = ent_reg.async_get_entity_id(
        "device_tracker", DOMAIN, f"{entry.entry_id}_gw_1100ffeeddccbbaa_location"
    )
    assert gw_on_loc is not None
    assert hass.states.get(gw_on_loc).attributes["latitude"] == 12.9716
    assert gw_off_loc is None

    # Tenant gateway summary sensor
    gw_count_id = ent_reg.async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_525493f7-9928-43cf-9725-ed71992d4531_gateways_count",
    )
    gw_count_state = hass.states.get(gw_count_id)
    assert gw_count_state is not None
    assert gw_count_state.state == "2"
    assert gw_count_state.attributes["online_count"] == 1
    assert gw_count_state.attributes["offline_count"] == 1
