"""Constants for the ChirpStack integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "chirpstack"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
    Platform.SENSOR,
    Platform.SWITCH,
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
CONF_WEBHOOK_ID = "webhook_id"

# Auth modes
AUTH_MODE_GLOBAL = "global"
AUTH_MODE_TENANT = "tenant"

# Options keys
CONF_SCAN_INTERVAL = "scan_interval"
CONF_OFFLINE_MULTIPLIER = "offline_multiplier"
CONF_OFFLINE_FALLBACK_HOURS = "offline_fallback_hours"
CONF_ENABLE_MQTT = "enable_mqtt"
CONF_MQTT_TOPIC_PREFIX = "mqtt_topic_prefix"
CONF_IGNORED_PAYLOAD_KEYS = "ignored_payload_keys"
CONF_PAYLOAD_UNIT_OVERRIDES = "payload_unit_overrides"
CONF_DOWNLINK_PRESETS = "downlink_presets"

# Defaults
DEFAULT_PORT = 8080
DEFAULT_USE_TLS = True
DEFAULT_VERIFY_SSL = True
DEFAULT_SCAN_INTERVAL = 60  # seconds
DEFAULT_OFFLINE_MULTIPLIER = 2.0
DEFAULT_OFFLINE_FALLBACK_HOURS = 24
DEFAULT_ENABLE_MQTT = False
DEFAULT_MQTT_TOPIC_PREFIX = "application/+/device/+/event/+"
MIN_OFFLINE_THRESHOLD_SECONDS = 300  # 5 minutes
PROFILE_CACHE_TTL = timedelta(minutes=15)
GRPC_TIMEOUT_SECONDS = 15.0
PAGE_SIZE = 100

# Home Assistant events (Phase 2 & 3)
EVENT_CHIRPSTACK_UPLINK = f"{DOMAIN}_uplink"
EVENT_CHIRPSTACK_JOIN = f"{DOMAIN}_join"
EVENT_CHIRPSTACK_STATUS = f"{DOMAIN}_status"
EVENT_CHIRPSTACK_EVENT = f"{DOMAIN}_event"

# Home Assistant services (Phase 3 & 5)
SERVICE_ENQUEUE_DOWNLINK = "enqueue_downlink"
SERVICE_FLUSH_QUEUE = "flush_queue"
SERVICE_ENQUEUE_MULTICAST_DOWNLINK = "enqueue_multicast_downlink"
SERVICE_SET_DEVICE_ENABLED = "set_device_enabled"
SERVICE_RESET_FRAME_COUNTERS = "reset_frame_counters"
SERVICE_SETUP_HTTP_INTEGRATION = "setup_http_integration"

ATTR_DEV_EUI = "dev_eui"
ATTR_DEVICE_ID = "device_id"
ATTR_F_PORT = "f_port"
ATTR_CONFIRMED = "confirmed"
ATTR_PAYLOAD_HEX = "payload_hex"
ATTR_PAYLOAD_BASE64 = "payload_base64"
ATTR_JSON_OBJECT = "json_object"
ATTR_ENTRY_ID = "entry_id"
ATTR_MULTICAST_GROUP_ID = "multicast_group_id"
ATTR_ENABLED = "enabled"
ATTR_APPLICATION_ID = "application_id"
ATTR_HA_BASE_URL = "ha_base_url"

# Telemetry persistence store
TELEMETRY_STORE_VERSION = 1
