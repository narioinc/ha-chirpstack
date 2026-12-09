"""Tests for ChirpStackTenantCoordinator online/offline logic and dynamic sync."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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
from custom_components.chirpstack.coordinator import lorawan_device_identifier
from custom_components.chirpstack.models import DeviceInfo


@pytest.mark.asyncio
async def test_dynamic_device_addition_and_removal(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
    sample_devices: list[DeviceInfo],
) -> None:
    """Verify newly added devices pop up and removed devices are cleaned up on refresh."""
    current_devices = list(sample_devices)
    mock_chirpstack_client.list_devices.side_effect = lambda app, _tname, _key: [
        d for d in current_devices if d.application_id == app.application_id
    ]

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-dyn.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Dynamic Hub",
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
    coordinator = next(iter(entry.runtime_data.coordinators.values()))
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    # Add a brand new offline device in ChirpStack and trigger refresh
    new_dev = DeviceInfo(
        dev_eui="3132333435363738",
        name="Brand New Offline Node",
        description="Added dynamically",
        application_id="app-1111",
        application_name="Smart Sensors",
        tenant_id="525493f7-9928-43cf-9725-ed71992d4531",
        tenant_name="Primary Tenant",
        device_profile_id="dp-1",
        device_profile_name="Milesight EM300",
        last_seen_at=None,
    )
    current_devices.append(new_dev)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert (
        dev_reg.async_get_device(
            identifiers={lorawan_device_identifier(entry.entry_id, "3132333435363738")}
        )
        is not None
    )
    new_conn_id = ent_reg.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_3132333435363738_connectivity"
    )
    assert new_conn_id and hass.states.get(new_conn_id).state == STATE_OFF

    # Now make it come online and remove an older device
    current_devices = [
        d for d in current_devices if d.dev_eui != "1112131415161718"
    ]
    current_devices[-1] = DeviceInfo(
        **{
            **new_dev.__dict__,
            "last_seen_at": datetime.now(UTC) - timedelta(seconds=30),
        }
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(new_conn_id).state == STATE_ON
    assert (
        dev_reg.async_get_device(
            identifiers={lorawan_device_identifier(entry.entry_id, "1112131415161718")}
        )
        is None
    )
