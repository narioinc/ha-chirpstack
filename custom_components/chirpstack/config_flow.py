"""Config flow, tenant subentry flow, and options flow for ChirpStack."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ChirpStackAuthError,
    ChirpStackClient,
    ChirpStackConnectionError,
    ChirpStackError,
    ChirpStackNotFoundError,
    ChirpStackPermissionError,
)
from .const import (
    AUTH_MODE_GLOBAL,
    AUTH_MODE_TENANT,
    CONF_API_KEY,
    CONF_AUTH_MODE,
    CONF_DOWNLINK_PRESETS,
    CONF_ENABLE_MQTT,
    CONF_HOST,
    CONF_HUB_NAME,
    CONF_IGNORED_PAYLOAD_KEYS,
    CONF_MQTT_TOPIC_PREFIX,
    CONF_OFFLINE_FALLBACK_HOURS,
    CONF_OFFLINE_MULTIPLIER,
    CONF_PAYLOAD_UNIT_OVERRIDES,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_TENANT_ID,
    CONF_TENANT_NAME,
    CONF_TENANTS,
    CONF_USE_TLS,
    CONF_VERIFY_SSL,
    CONF_WEBHOOK_ID,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_MQTT_TOPIC_PREFIX,
    DEFAULT_OFFLINE_FALLBACK_HOURS,
    DEFAULT_OFFLINE_MULTIPLIER,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USE_TLS,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    SUBENTRY_TYPE_TENANT,
)
from .models import TenantInfo


def _make_client(data: dict[str, Any]) -> ChirpStackClient:
    """Create a temporary ChirpStackClient from config data."""
    return ChirpStackClient(
        host=str(data[CONF_HOST]).strip(),
        port=int(data.get(CONF_PORT, DEFAULT_PORT)),
        use_tls=bool(data.get(CONF_USE_TLS, DEFAULT_USE_TLS)),
        verify_ssl=bool(data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)),
    )


async def _validate_tenant_access(
    client: ChirpStackClient, tenant_id: str, api_key: str
) -> TenantInfo:
    """Validate that an API key can access a specific tenant and its applications."""
    tenant = await client.get_tenant(tenant_id, api_key)
    await client.list_applications(tenant_id, api_key)
    return tenant


class ChirpStackConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a ChirpStack v4 Server Hub."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow state."""
        self._server_data: dict[str, Any] = {}
        self._global_api_key: str | None = None
        self._discovered_tenants: list[TenantInfo] = []

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentry types supported by this ChirpStack hub."""
        return {SUBENTRY_TYPE_TENANT: TenantSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return ChirpStackOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Collect ChirpStack server connection details and auth mode."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            unique_id = f"{host.lower()}:{port}"

            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()

            hub_name = (user_input.get(CONF_HUB_NAME) or "").strip() or f"ChirpStack ({host}:{port})"
            self._server_data = {
                CONF_HOST: host,
                CONF_PORT: port,
                CONF_USE_TLS: bool(user_input[CONF_USE_TLS]),
                CONF_VERIFY_SSL: bool(user_input[CONF_VERIFY_SSL]),
                CONF_AUTH_MODE: user_input[CONF_AUTH_MODE],
                CONF_HUB_NAME: hub_name,
            }

            if user_input[CONF_AUTH_MODE] == AUTH_MODE_GLOBAL:
                return await self.async_step_auth_global()
            return await self.async_step_auth_tenant()

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Required(CONF_USE_TLS, default=DEFAULT_USE_TLS): bool,
                vol.Required(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): bool,
                vol.Required(CONF_AUTH_MODE, default=AUTH_MODE_GLOBAL): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(
                                value=AUTH_MODE_GLOBAL, label="Global API Key"
                            ),
                            SelectOptionDict(
                                value=AUTH_MODE_TENANT, label="Tenant API Key"
                            ),
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_HUB_NAME, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_auth_global(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2a: Authenticate with a ChirpStack Global API Key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            client = _make_client(self._server_data)
            try:
                tenants = await client.list_tenants(api_key)
            except ChirpStackAuthError:
                errors["base"] = "invalid_auth"
            except ChirpStackPermissionError:
                errors["base"] = "not_global_key"
            except ChirpStackConnectionError:
                errors["base"] = "cannot_connect"
            except ChirpStackError:
                errors["base"] = "unknown"
            else:
                self._global_api_key = api_key
                self._discovered_tenants = tenants
                return await self.async_step_select_tenants()
            finally:
                await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="auth_global", data_schema=schema, errors=errors
        )

    async def async_step_select_tenants(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 3 (Global mode): Select initial tenant(s) to add to the hub."""
        if user_input is not None:
            selected_ids: list[str] = user_input.get(CONF_TENANTS, [])
            tenants_by_id = {t.tenant_id: t for t in self._discovered_tenants}
            subentries = [
                {
                    "data": {
                        CONF_TENANT_ID: tid,
                        CONF_TENANT_NAME: tenants_by_id[tid].name,
                        CONF_API_KEY: None,
                    },
                    "subentry_type": SUBENTRY_TYPE_TENANT,
                    "title": tenants_by_id[tid].name,
                    "unique_id": tid,
                }
                for tid in selected_ids
                if tid in tenants_by_id
            ]
            entry_data = {
                **self._server_data,
                CONF_API_KEY: self._global_api_key,
            }
            return self.async_create_entry(
                title=self._server_data[CONF_HUB_NAME],
                data=entry_data,
                subentries=subentries,
            )

        options = [
            SelectOptionDict(
                value=t.tenant_id,
                label=f"{t.name} ({t.tenant_id})",
            )
            for t in self._discovered_tenants
        ]
        default_selected = [t.tenant_id for t in self._discovered_tenants[:1]]

        schema = vol.Schema(
            {
                vol.Optional(CONF_TENANTS, default=default_selected): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="select_tenants", data_schema=schema)

    async def async_step_auth_tenant(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2b: Authenticate with a Tenant ID and Tenant-scoped API Key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            tenant_id = user_input[CONF_TENANT_ID].strip()
            api_key = user_input[CONF_API_KEY].strip()
            client = _make_client(self._server_data)
            try:
                tenant = await _validate_tenant_access(client, tenant_id, api_key)
            except ChirpStackAuthError:
                errors["base"] = "invalid_auth"
            except ChirpStackPermissionError:
                errors["base"] = "invalid_tenant_permission"
            except ChirpStackNotFoundError:
                errors["base"] = "tenant_not_found"
            except ChirpStackConnectionError:
                errors["base"] = "cannot_connect"
            except ChirpStackError:
                errors["base"] = "unknown"
            else:
                entry_data = {
                    **self._server_data,
                    CONF_API_KEY: None,
                }
                subentries = [
                    {
                        "data": {
                            CONF_TENANT_ID: tenant.tenant_id,
                            CONF_TENANT_NAME: tenant.name,
                            CONF_API_KEY: api_key,
                        },
                        "subentry_type": SUBENTRY_TYPE_TENANT,
                        "title": tenant.name,
                        "unique_id": tenant.tenant_id,
                    }
                ]
                return self.async_create_entry(
                    title=self._server_data[CONF_HUB_NAME],
                    data=entry_data,
                    subentries=subentries,
                )
            finally:
                await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_TENANT_ID): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="auth_tenant", data_schema=schema, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow reconfiguring hub connection details or global API key."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            use_tls = bool(user_input[CONF_USE_TLS])
            verify_ssl = bool(user_input[CONF_VERIFY_SSL])
            hub_name = (user_input.get(CONF_HUB_NAME) or "").strip() or reconfigure_entry.title
            raw_key = (user_input.get(CONF_API_KEY) or "").strip()
            effective_global_key = raw_key or reconfigure_entry.data.get(CONF_API_KEY)

            candidate_data = {
                **reconfigure_entry.data,
                CONF_HOST: host,
                CONF_PORT: port,
                CONF_USE_TLS: use_tls,
                CONF_VERIFY_SSL: verify_ssl,
                CONF_HUB_NAME: hub_name,
                CONF_API_KEY: effective_global_key,
                CONF_AUTH_MODE: (
                    AUTH_MODE_GLOBAL if effective_global_key else AUTH_MODE_TENANT
                ),
            }

            client = _make_client(candidate_data)
            try:
                if effective_global_key:
                    await client.list_tenants(effective_global_key)
                else:
                    # Validate connectivity using the first configured tenant subentry
                    for sub in reconfigure_entry.subentries.values():
                        sub_key = sub.data.get(CONF_API_KEY)
                        if sub_key:
                            await _validate_tenant_access(
                                client, sub.data[CONF_TENANT_ID], sub_key
                            )
                            break
            except ChirpStackAuthError:
                errors["base"] = "invalid_auth"
            except ChirpStackPermissionError:
                errors["base"] = "not_global_key"
            except ChirpStackConnectionError:
                errors["base"] = "cannot_connect"
            except ChirpStackError:
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    title=hub_name,
                    data=candidate_data,
                )
            finally:
                await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST, default=reconfigure_entry.data.get(CONF_HOST, "")
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Required(
                    CONF_PORT,
                    default=reconfigure_entry.data.get(CONF_PORT, DEFAULT_PORT),
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Required(
                    CONF_USE_TLS,
                    default=reconfigure_entry.data.get(CONF_USE_TLS, DEFAULT_USE_TLS),
                ): bool,
                vol.Required(
                    CONF_VERIFY_SSL,
                    default=reconfigure_entry.data.get(
                        CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL
                    ),
                ): bool,
                vol.Optional(
                    CONF_HUB_NAME,
                    default=reconfigure_entry.data.get(
                        CONF_HUB_NAME, reconfigure_entry.title
                    ),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(CONF_API_KEY, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication when the hub global API key fails."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm new global API key during reauthentication."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            client = _make_client(dict(reauth_entry.data))
            try:
                await client.list_tenants(api_key)
            except ChirpStackAuthError:
                errors["base"] = "invalid_auth"
            except ChirpStackPermissionError:
                errors["base"] = "not_global_key"
            except ChirpStackConnectionError:
                errors["base"] = "cannot_connect"
            except ChirpStackError:
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={CONF_API_KEY: api_key},
                )
            finally:
                await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )


class TenantSubentryFlow(ConfigSubentryFlow):
    """Handle adding and reconfiguring ChirpStack tenants inside a Hub."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new tenant subentry to the parent ChirpStack Hub."""
        parent_entry = self._get_entry()
        existing_tenant_ids = {
            sub.data[CONF_TENANT_ID]
            for sub in parent_entry.subentries.values()
            if sub.subentry_type == SUBENTRY_TYPE_TENANT
            and CONF_TENANT_ID in sub.data
        }
        hub_global_key: str | None = parent_entry.data.get(CONF_API_KEY)

        if hub_global_key:
            return await self._async_add_tenant_global(
                parent_entry, hub_global_key, existing_tenant_ids, user_input
            )
        return await self._async_add_tenant_key(
            parent_entry, existing_tenant_ids, user_input
        )

    async def _async_add_tenant_global(
        self,
        parent_entry: ConfigEntry,
        hub_global_key: str,
        existing_tenant_ids: set[str],
        user_input: dict[str, Any] | None,
    ) -> SubentryFlowResult:
        """Add a tenant using the parent hub's Global API Key."""
        errors: dict[str, str] = {}
        client = _make_client(dict(parent_entry.data))
        try:
            all_tenants = await client.list_tenants(hub_global_key)
        except ChirpStackAuthError:
            return self.async_abort(reason="invalid_auth")
        except ChirpStackConnectionError:
            return self.async_abort(reason="cannot_connect")
        except ChirpStackError:
            return self.async_abort(reason="unknown")
        finally:
            await client.async_close()

        available = [t for t in all_tenants if t.tenant_id not in existing_tenant_ids]
        if not available:
            return self.async_abort(reason="all_tenants_configured")

        available_by_id = {t.tenant_id: t for t in available}

        if user_input is not None:
            tenant_id = user_input[CONF_TENANT_ID]
            override_key = (user_input.get(CONF_API_KEY) or "").strip() or None
            tenant = available_by_id[tenant_id]

            if override_key:
                verify_client = _make_client(dict(parent_entry.data))
                try:
                    tenant = await _validate_tenant_access(
                        verify_client, tenant_id, override_key
                    )
                except ChirpStackAuthError:
                    errors["base"] = "invalid_auth"
                except ChirpStackPermissionError:
                    errors["base"] = "invalid_tenant_permission"
                except ChirpStackConnectionError:
                    errors["base"] = "cannot_connect"
                except ChirpStackError:
                    errors["base"] = "unknown"
                finally:
                    await verify_client.async_close()

            if not errors:
                return self.async_create_entry(
                    title=tenant.name,
                    data={
                        CONF_TENANT_ID: tenant.tenant_id,
                        CONF_TENANT_NAME: tenant.name,
                        CONF_API_KEY: override_key,
                    },
                    unique_id=tenant.tenant_id,
                )

        options = [
            SelectOptionDict(
                value=t.tenant_id,
                label=f"{t.name} ({t.tenant_id})",
            )
            for t in available
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_TENANT_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_API_KEY, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def _async_add_tenant_key(
        self,
        parent_entry: ConfigEntry,
        existing_tenant_ids: set[str],
        user_input: dict[str, Any] | None,
    ) -> SubentryFlowResult:
        """Add a tenant by providing its Tenant ID and Tenant-scoped API Key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            tenant_id = user_input[CONF_TENANT_ID].strip()
            api_key = user_input[CONF_API_KEY].strip()

            if tenant_id in existing_tenant_ids:
                errors["base"] = "already_configured"
            else:
                client = _make_client(dict(parent_entry.data))
                try:
                    tenant = await _validate_tenant_access(client, tenant_id, api_key)
                except ChirpStackAuthError:
                    errors["base"] = "invalid_auth"
                except ChirpStackPermissionError:
                    errors["base"] = "invalid_tenant_permission"
                except ChirpStackNotFoundError:
                    errors["base"] = "tenant_not_found"
                except ChirpStackConnectionError:
                    errors["base"] = "cannot_connect"
                except ChirpStackError:
                    errors["base"] = "unknown"
                else:
                    return self.async_create_entry(
                        title=tenant.name,
                        data={
                            CONF_TENANT_ID: tenant.tenant_id,
                            CONF_TENANT_NAME: tenant.name,
                            CONF_API_KEY: api_key,
                        },
                        unique_id=tenant.tenant_id,
                    )
                finally:
                    await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_TENANT_ID): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing tenant subentry (e.g., rotate tenant API key)."""
        parent_entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        tenant_id: str = subentry.data[CONF_TENANT_ID]
        hub_global_key: str | None = parent_entry.data.get(CONF_API_KEY)
        errors: dict[str, str] = {}

        if user_input is not None:
            new_key = (user_input.get(CONF_API_KEY) or "").strip() or None
            effective_key = new_key or hub_global_key
            if not effective_key:
                errors["base"] = "api_key_required"
            else:
                client = _make_client(dict(parent_entry.data))
                try:
                    tenant = await _validate_tenant_access(
                        client, tenant_id, effective_key
                    )
                except ChirpStackAuthError:
                    errors["base"] = "invalid_auth"
                except ChirpStackPermissionError:
                    errors["base"] = "invalid_tenant_permission"
                except ChirpStackConnectionError:
                    errors["base"] = "cannot_connect"
                except ChirpStackError:
                    errors["base"] = "unknown"
                else:
                    return self.async_update_reload_and_abort(
                        parent_entry,
                        subentry,
                        title=tenant.name,
                        data_updates={
                            CONF_TENANT_NAME: tenant.name,
                            CONF_API_KEY: new_key,
                        },
                    )
                finally:
                    await client.async_close()

        schema = vol.Schema(
            {
                vol.Optional(CONF_API_KEY, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "tenant_name": subentry.title,
                "tenant_id": tenant_id,
            },
        )


class ChirpStackOptionsFlow(OptionsFlow):
    """Handle hub-level options for ChirpStack (polling, offline, MQTT/Webhook)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure polling interval, offline thresholds, and real-time MQTT telemetry."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        webhook_id = self.config_entry.data.get(CONF_WEBHOOK_ID, "<not-initialized>")
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=10,
                        max=3600,
                        step=5,
                        unit_of_measurement="seconds",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_OFFLINE_MULTIPLIER,
                    default=opts.get(
                        CONF_OFFLINE_MULTIPLIER, DEFAULT_OFFLINE_MULTIPLIER
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1.0,
                        max=10.0,
                        step=0.5,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_OFFLINE_FALLBACK_HOURS,
                    default=opts.get(
                        CONF_OFFLINE_FALLBACK_HOURS, DEFAULT_OFFLINE_FALLBACK_HOURS
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=720,
                        step=1,
                        unit_of_measurement="hours",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_ENABLE_MQTT,
                    default=opts.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT),
                ): bool,
                vol.Optional(
                    CONF_MQTT_TOPIC_PREFIX,
                    default=opts.get(
                        CONF_MQTT_TOPIC_PREFIX, DEFAULT_MQTT_TOPIC_PREFIX
                    ),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_IGNORED_PAYLOAD_KEYS,
                    default=opts.get(CONF_IGNORED_PAYLOAD_KEYS, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_PAYLOAD_UNIT_OVERRIDES,
                    default=opts.get(CONF_PAYLOAD_UNIT_OVERRIDES, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_DOWNLINK_PRESETS,
                    default=opts.get(CONF_DOWNLINK_PRESETS, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            description_placeholders={
                "webhook_path": f"/api/webhook/{webhook_id}",
            },
        )
