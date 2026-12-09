"""Tests for Phase 3 downlink services and Flush Queue button."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.chirpstack.const import (
    ATTR_CONFIRMED,
    ATTR_DEV_EUI,
    ATTR_F_PORT,
    ATTR_JSON_OBJECT,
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
    SERVICE_ENQUEUE_DOWNLINK,
    SERVICE_FLUSH_QUEUE,
)


@pytest.mark.asyncio
async def test_downlink_services_and_flush_button(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify enqueue_downlink (hex & JSON), flush_queue service, and button press."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-dl.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Downlink Hub",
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

    # 1. Enqueue hex downlink with response
    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_ENQUEUE_DOWNLINK,
        {
            ATTR_DEV_EUI: "0102030405060708",
            ATTR_F_PORT: 2,
            ATTR_CONFIRMED: True,
            ATTR_PAYLOAD_HEX: "01ff",
        },
        blocking=True,
        return_response=True,
    )
    assert response["id"] == "queue-item-123"
    mock_chirpstack_client.enqueue_downlink.assert_awaited_once_with(
        dev_eui="0102030405060708",
        f_port=2,
        api_key="global-key",
        data=b"\x01\xff",
        confirmed=True,
        json_object=None,
    )

    # 2. Enqueue JSON object downlink
    await hass.services.async_call(
        DOMAIN,
        SERVICE_ENQUEUE_DOWNLINK,
        {
            ATTR_DEV_EUI: "0102030405060708",
            ATTR_F_PORT: 3,
            ATTR_JSON_OBJECT: {"relay": True},
        },
        blocking=True,
    )
    assert mock_chirpstack_client.enqueue_downlink.await_count == 2
    assert (
        mock_chirpstack_client.enqueue_downlink.await_args.kwargs["json_object"]
        == {"relay": True}
    )

    # 3. Invalid payload (neither hex, base64, nor json_object) raises ServiceValidationError
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_ENQUEUE_DOWNLINK,
            {ATTR_DEV_EUI: "0102030405060708", ATTR_F_PORT: 1},
            blocking=True,
        )

    # 4. Flush queue service
    await hass.services.async_call(
        DOMAIN,
        SERVICE_FLUSH_QUEUE,
        {ATTR_DEV_EUI: "0102030405060708"},
        blocking=True,
    )
    mock_chirpstack_client.flush_queue.assert_awaited_once_with(
        "0102030405060708", "global-key"
    )

    # 5. Press the Flush Downlink Queue button entity
    ent_reg = er.async_get(hass)
    btn_id = ent_reg.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_0102030405060708_flush_queue"
    )
    assert btn_id is not None
    await hass.services.async_call(
        "button", "press", {"entity_id": btn_id}, blocking=True
    )
    assert mock_chirpstack_client.flush_queue.await_count == 2
