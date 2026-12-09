"""Constants for the ChirpStack integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "chirpstack"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
]

# Subentry types
SUBENTRY_TYPE_TENANT = "tenant"

# Config entry data keys
CONF_HOST = "host"
CONF_PORT = "port"
CONF_USE_TLS = "use_tls"
CONF_VERIFY_SSL = "verify_ssl"
CONF_HUB_NAME = "hub_name"
CONF_AUTH_MODE = "auth_mode"
CONF_API_KEY = "api_key"
CONF_TENANT_ID = "tenant_id"
CONF_TENANT_NAME = "tenant_name"
CONF_TENANTS = "tenants"

# Auth modes
AUTH_MODE_GLOBAL = "global"
AUTH_MODE_TENANT = "tenant"

# Options keys
CONF_SCAN_INTERVAL = "scan_interval"
CONF_OFFLINE_MULTIPLIER = "offline_multiplier"
CONF_OFFLINE_FALLBACK_HOURS = "offline_fallback_hours"

# Defaults
DEFAULT_PORT = 8080
DEFAULT_USE_TLS = True
DEFAULT_VERIFY_SSL = True
DEFAULT_SCAN_INTERVAL = 60  # seconds
DEFAULT_OFFLINE_MULTIPLIER = 2.0
DEFAULT_OFFLINE_FALLBACK_HOURS = 24
MIN_OFFLINE_THRESHOLD_SECONDS = 300  # 5 minutes
PROFILE_CACHE_TTL = timedelta(minutes=15)
GRPC_TIMEOUT_SECONDS = 15.0
PAGE_SIZE = 100
