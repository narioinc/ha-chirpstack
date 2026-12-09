"""Tests for ChirpStack config flow, tenant subentry flow, and options flow."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.chirpstack.api import (
    ChirpStackAuthError,
    ChirpStackPermissionError,
)
from custom_components.chirpstack.const import (
    AUTH_MODE_GLOBAL,
    AUTH_MODE_TENANT,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_HOST,
    CONF_HUB_NAME,
    CONF_OFFLINE_FALLBACK_HOURS,
    CONF_OFFLINE_MULTIPLIER,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_TENANT_ID,
    CONF_TENANTS,
    CONF_USE_TLS,
    CONF_VERIFY_SSL,
    DOMAIN,
    SUBENTRY_TYPE_TENANT,
)


@pytest.mark.asyncio
async def test_global_key_flow_and_add_second_tenant_subentry(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Test creating a hub with a Global API Key and adding a second tenant."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-prod.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "Prod ChirpStack",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth_global"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_API_KEY: "global-secret-key"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_tenants"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TENANTS: ["525493f7-9928-43cf-9725-ed71992d4531"]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.title == "Prod ChirpStack"
    assert entry.data[CONF_API_KEY] == "global-secret-key"
    assert len(entry.subentries) == 1

    # Add the second tenant inside the same ChirpStack Hub via subentry flow
    sub_result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_TENANT),
        context={"source": config_entries.SOURCE_USER},
    )
    assert sub_result["type"] is FlowResultType.FORM
    assert sub_result["step_id"] == "user"

    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            CONF_TENANT_ID: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            CONF_API_KEY: "",
        },
    )
    assert sub_result["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.subentries) == 2

    # Attempting to add a 3rd tenant when none remain aborts cleanly
    sub_result_3 = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_TENANT),
        context={"source": config_entries.SOURCE_USER},
    )
    assert sub_result_3["type"] is FlowResultType.ABORT
    assert sub_result_3["reason"] == "all_tenants_configured"


@pytest.mark.asyncio
async def test_tenant_key_flow_and_multi_hub(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Test creating a hub with a Tenant API key, adding another tenant, and adding a second hub."""
    # Hub 1 with Tenant API Key
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-site1.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_TENANT,
            CONF_HUB_NAME: "Site 1",
        },
    )
    assert result["step_id"] == "auth_tenant"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TENANT_ID: "525493f7-9928-43cf-9725-ed71992d4531",
            CONF_API_KEY: "tenant-1-key",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    hub1 = result["result"]
    assert hub1.data[CONF_API_KEY] is None
    assert len(hub1.subentries) == 1

    # Add a second tenant to Hub 1 using its own Tenant ID + API Key
    sub_result = await hass.config_entries.subentries.async_init(
        (hub1.entry_id, SUBENTRY_TYPE_TENANT),
        context={"source": config_entries.SOURCE_USER},
    )
    sub_result = await hass.config_entries.subentries.async_configure(
        sub_result["flow_id"],
        {
            CONF_TENANT_ID: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            CONF_API_KEY: "tenant-2-key",
        },
    )
    assert sub_result["type"] is FlowResultType.CREATE_ENTRY
    assert len(hub1.subentries) == 2

    # Add a completely separate ChirpStack Server Hub (Hub 2)
    result2 = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result2 = await hass.config_entries.flow.async_configure(
        result2["flow_id"],
        {
            CONF_HOST: "cs-site2.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: True,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_TENANT,
            CONF_HUB_NAME: "Site 2",
        },
    )
    result2 = await hass.config_entries.flow.async_configure(
        result2["flow_id"],
        {
            CONF_TENANT_ID: "525493f7-9928-43cf-9725-ed71992d4531",
            CONF_API_KEY: "site2-tenant-key",
        },
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


@pytest.mark.asyncio
async def test_global_key_rejects_tenant_key_permission_error(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify permission error in global mode surfaces not_global_key."""
    mock_chirpstack_client.list_tenants.side_effect = ChirpStackPermissionError("denied")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_GLOBAL,
            CONF_HUB_NAME: "",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_API_KEY: "tenant-scoped-key"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_global_key"}


@pytest.mark.asyncio
async def test_options_flow(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify OptionsFlow works cleanly without setting config_entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-opts.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_TENANT,
            CONF_HUB_NAME: "Opts Hub",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TENANT_ID: "525493f7-9928-43cf-9725-ed71992d4531",
            CONF_API_KEY: "tenant-key",
        },
    )
    entry = result["result"]

    opt_result = await hass.config_entries.options.async_init(entry.entry_id)
    assert opt_result["type"] is FlowResultType.FORM
    opt_result = await hass.config_entries.options.async_configure(
        opt_result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 120,
            CONF_OFFLINE_MULTIPLIER: 3.0,
            CONF_OFFLINE_FALLBACK_HOURS: 48,
        },
    )
    assert opt_result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SCAN_INTERVAL] == 120
    assert entry.options[CONF_OFFLINE_MULTIPLIER] == 3.0
    assert entry.options[CONF_OFFLINE_FALLBACK_HOURS] == 48


@pytest.mark.asyncio
async def test_invalid_auth_on_tenant_flow(
    hass: HomeAssistant,
    mock_chirpstack_client: MagicMock,
) -> None:
    """Verify invalid API key in tenant mode shows invalid_auth."""
    mock_chirpstack_client.get_tenant.side_effect = ChirpStackAuthError("bad token")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "cs-auth.local",
            CONF_PORT: 8080,
            CONF_USE_TLS: False,
            CONF_VERIFY_SSL: True,
            CONF_AUTH_MODE: AUTH_MODE_TENANT,
            CONF_HUB_NAME: "Auth Hub",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TENANT_ID: "525493f7-9928-43cf-9725-ed71992d4531",
            CONF_API_KEY: "invalid",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
