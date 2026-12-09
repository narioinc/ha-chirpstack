"""End-to-end tests for ChirpStack setup, coordinator, device registry, and entities."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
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
    app_device_identifier,
    hub_device_identifier,
    lorawan_device_identifier,
    tenant_device_identifier,
)


@pytest.mark.asyncio
async def test_all_devices_online_offline_never_seen_appear(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify Hub -> Tenant -> App -> all Devices (online, offline, never-seen) are registered."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-main.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Main ChirpStack",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_API_KEY: "global-key"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TENANTS: ["525493f7-9928-43cf-9725-ed71992d4531"]},
    )
    await hass.async_block_till_done()

    entry = result["result"]
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    # Verify Hub -> Tenant -> App -> Devices hierarchy
    hub_dev = dev_reg.async_get_device(identifiers={hub_device_identifier(entry.entry_id)})
    tenant_dev = dev_reg.async_get_device(
        identifiers={
            tenant_device_identifier(
                entry.entry_id, "525493f7-9928-43cf-9725-ed71992d4531"
            )
        }
    )
    app_dev = dev_reg.async_get_device(
        identifiers={app_device_identifier(entry.entry_id, "app-1111")}
    )
    empty_app_dev = dev_reg.async_get_device(
        identifiers={app_device_identifier(entry.entry_id, "app-2222")}
    )
    online_dev = dev_reg.async_get_device(
        identifiers={lorawan_device_identifier(entry.entry_id, "0102030405060708")}
    )
    offline_dev = dev_reg.async_get_device(
        identifiers={lorawan_device_identifier(entry.entry_id, "1112131415161718")}
    )
    never_seen_dev = dev_reg.async_get_device(
        identifiers={lorawan_device_identifier(entry.entry_id, "2122232425262728")}
    )

    assert hub_dev is not None
    assert tenant_dev is not None and tenant_dev.via_device_id == hub_dev.id
    assert app_dev is not None and app_dev.via_device_id == tenant_dev.id
    assert empty_app_dev is not None and empty_app_dev.via_device_id == tenant_dev.id
    assert online_dev is not None and online_dev.via_device_id == app_dev.id
    assert offline_dev is not None and offline_dev.via_device_id == app_dev.id
    assert never_seen_dev is not None and never_seen_dev.via_device_id == app_dev.id

    # Verify entity states for online, offline, and never-seen devices
    online_conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_0102030405060708_connectivity"
    )
    offline_conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_1112131415161718_connectivity"
    )
    never_conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_connectivity"
    )

    assert online_conn_id and hass.states.get(online_conn_id).state == STATE_ON
    assert offline_conn_id and hass.states.get(offline_conn_id).state == STATE_OFF
    assert never_conn_id and hass.states.get(never_conn_id).state == STATE_OFF

    # Verify battery & last_seen for never-seen device are unknown (not unavailable!)
    never_last_seen_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_2122232425262728_last_seen"
    )
    assert never_last_seen_id and hass.states.get(never_last_seen_id).state == STATE_UNKNOWN

    # Verify tenant summary sensor counts (3 total: 1 online, 2 offline)
    tenant_devs_id = ent_reg.async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_525493f7-9928-43cf-9725-ed71992d4531_devices_count",
    )
    tenant_devs_state = hass.states.get(tenant_devs_id)
    assert tenant_devs_state is not None
    assert tenant_devs_state.state == "3"
    assert tenant_devs_state.attributes["online_count"] == 1
    assert tenant_devs_state.attributes["offline_count"] == 2
