"""Real-time ChirpStack v4 telemetry ingestion via Webhook and MQTT (Phase 2)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_TOPIC_PREFIX,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_MQTT_TOPIC_PREFIX,
    DOMAIN,
    EVENT_CHIRPSTACK_EVENT,
    EVENT_CHIRPSTACK_JOIN,
    EVENT_CHIRPSTACK_STATUS,
    EVENT_CHIRPSTACK_UPLINK,
)
from .models import DeviceTelemetry

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .models import HubRuntimeData

_LOGGER = logging.getLogger(__name__)

_LAT_KEYS = {"latitude", "lat"}
_LON_KEYS = {"longitude", "lon", "lng"}
_ALT_KEYS = {"altitude", "alt"}


def flatten_decoded_object(
    obj: dict[str, Any],
    prefix: str = "",
) -> tuple[dict[str, Any], float | None, float | None, float | None]:
    """Flatten a ChirpStack decoded `object` JSON dict and extract GPS coordinates.

    Returns (flat_values, latitude, longitude, altitude).
    """
    flat: dict[str, Any] = {}
    lat: float | None = None
    lon: float | None = None
    alt: float | None = None

    def _extract_gps(mapping: dict[str, Any]) -> bool:
        nonlocal lat, lon, alt
        lower_map = {k.lower(): v for k, v in mapping.items()}
        found_lat = next(
            (lower_map[k] for k in _LAT_KEYS if k in lower_map and isinstance(lower_map[k], (int, float))),
            None,
        )
        found_lon = next(
            (lower_map[k] for k in _LON_KEYS if k in lower_map and isinstance(lower_map[k], (int, float))),
            None,
        )
        if (
            found_lat is not None
            and found_lon is not None
            and (float(found_lat) != 0.0 or float(found_lon) != 0.0)
        ):
            lat = float(found_lat)
            lon = float(found_lon)
            found_alt = next(
                (lower_map[k] for k in _ALT_KEYS if k in lower_map and isinstance(lower_map[k], (int, float))),
                None,
            )
            if found_alt is not None:
                alt = float(found_alt)
            return True
        return False

    _extract_gps(obj)

    for key, value in obj.items():
        if value is None:
            continue
        full_key = f"{prefix}_{key}" if prefix else key
        lower_key = key.lower()

        if isinstance(value, dict):
            if _extract_gps(value):
                # Also keep any non-GPS keys inside the nested dict
                for sub_k, sub_v in value.items():
                    if sub_k.lower() in (_LAT_KEYS | _LON_KEYS | _ALT_KEYS):
                        continue
                    if isinstance(sub_v, (bool, int, float, str)):
                        flat[f"{full_key}_{sub_k}"] = sub_v
            else:
                sub_flat, sub_lat, sub_lon, sub_alt = flatten_decoded_object(
                    value, prefix=full_key
                )
                flat.update(sub_flat)
                if sub_lat is not None and lat is None:
                    lat, lon, alt = sub_lat, sub_lon, sub_alt
        elif isinstance(value, (bool, int, float, str)):
            if lower_key in (_LAT_KEYS | _LON_KEYS | _ALT_KEYS) and lat is not None:
                continue
            flat[full_key] = value

    return flat, lat, lon, alt


def parse_uplink_telemetry(
    payload: dict[str, Any],
    existing: DeviceTelemetry | None = None,
) -> DeviceTelemetry:
    """Parse a ChirpStack v4 `up` JSON event into DeviceTelemetry."""
    dev_info = payload.get("deviceInfo") or {}
    dev_eui = str(dev_info.get("devEui") or payload.get("devEui") or "")

    now = datetime.now(UTC)
    telemetry = existing or DeviceTelemetry(dev_eui=dev_eui)
    telemetry.last_uplink_at = now

    if "fCnt" in payload and payload["fCnt"] is not None:
        new_fcnt = int(payload["fCnt"])
        if telemetry.f_cnt is not None and new_fcnt > telemetry.f_cnt:
            gap = new_fcnt - telemetry.f_cnt - 1
            if 0 < gap < 1000:
                telemetry.missed_frames += gap
            telemetry.total_frames += 1 + (gap if 0 < gap < 1000 else 0)
        elif telemetry.f_cnt is None or new_fcnt < telemetry.f_cnt:
            # First frame seen or counter reset/rejoin
            telemetry.total_frames = 1
            telemetry.missed_frames = 0
        telemetry.f_cnt = new_fcnt
    if "fPort" in payload and payload["fPort"] is not None:
        telemetry.f_port = int(payload["fPort"])
    if "dr" in payload and payload["dr"] is not None:
        telemetry.dr = int(payload["dr"])
    if "devAddr" in payload and payload["devAddr"]:
        telemetry.dev_addr = str(payload["devAddr"])

    tx_info = payload.get("txInfo") or {}
    if "frequency" in tx_info and tx_info["frequency"] is not None:
        telemetry.frequency = int(tx_info["frequency"])

    rx_info = payload.get("rxInfo") or []
    if isinstance(rx_info, list) and rx_info:
        telemetry.gateway_count = len(rx_info)
        best_rx: dict[str, Any] | None = None
        best_rssi: float | None = None
        snrs: list[float] = []
        for rx in rx_info:
            if not isinstance(rx, dict):
                continue
            rssi_val = rx.get("rssi")
            if isinstance(rssi_val, (int, float)):
                f_rssi = float(rssi_val)
                if best_rssi is None or f_rssi > best_rssi:
                    best_rssi = f_rssi
                    best_rx = rx
            snr_val = rx.get("snr")
            if isinstance(snr_val, (int, float)):
                snrs.append(float(snr_val))
        if best_rssi is not None:
            telemetry.rssi = best_rssi
        if best_rx is not None and best_rx.get("gatewayId"):
            telemetry.best_gateway_id = str(best_rx["gatewayId"])
        if snrs:
            telemetry.snr = max(snrs)

    decoded = payload.get("object")
    if isinstance(decoded, dict) and decoded:
        flat, lat, lon, alt = flatten_decoded_object(decoded)
        telemetry.decoded_values.update(flat)
        if lat is not None and lon is not None:
            telemetry.latitude = lat
            telemetry.longitude = lon
            telemetry.altitude = alt

    return telemetry


def dispatch_chirpstack_event(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    event_type: str,
    payload: dict[str, Any],
) -> bool:
    """Route a ChirpStack v4 event payload to the matching tenant coordinator.

    Returns True if routed to a known tenant/device on this hub.
    """
    dev_info = payload.get("deviceInfo") or {}
    tenant_id = str(dev_info.get("tenantId") or "")
    dev_eui = str(dev_info.get("devEui") or payload.get("devEui") or "")
    if not dev_eui:
        return False

    runtime_data = entry.runtime_data
    target_coord = None
    for coord in runtime_data.coordinators.values():
        if tenant_id and coord.tenant_id == tenant_id:
            target_coord = coord
            break
        if coord.data and dev_eui in coord.data.devices:
            target_coord = coord
            break

    if target_coord is None:
        return False

    target_coord.async_process_realtime_event(event_type, payload)

    # Fire Home Assistant event bus events for automations
    base_event_data: dict[str, Any] = {
        "entry_id": entry.entry_id,
        "tenant_id": target_coord.tenant_id,
        "tenant_name": target_coord.tenant_name,
        "application_id": dev_info.get("applicationId"),
        "application_name": dev_info.get("applicationName"),
        "dev_eui": dev_eui,
        "device_name": dev_info.get("deviceName"),
    }
    if event_type == "up":
        hass.bus.async_fire(
            EVENT_CHIRPSTACK_UPLINK,
            {
                **base_event_data,
                "f_cnt": payload.get("fCnt"),
                "f_port": payload.get("fPort"),
                "dr": payload.get("dr"),
                "object": payload.get("object"),
                "data": payload.get("data"),
            },
        )
    elif event_type == "join":
        hass.bus.async_fire(
            EVENT_CHIRPSTACK_JOIN,
            {
                **base_event_data,
                "dev_addr": payload.get("devAddr"),
            },
        )
    elif event_type == "status":
        hass.bus.async_fire(
            EVENT_CHIRPSTACK_STATUS,
            {
                **base_event_data,
                "margin": payload.get("margin"),
                "external_power_source": payload.get("externalPowerSource"),
                "battery_level": payload.get("batteryLevel"),
            },
        )
    else:
        hass.bus.async_fire(
            EVENT_CHIRPSTACK_EVENT,
            {
                **base_event_data,
                "event_type": event_type,
                "payload": payload,
            },
        )

    return True


async def async_register_hub_webhook(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
    webhook_id: str,
) -> None:
    """Register the Home Assistant HTTP webhook for ChirpStack HTTP integration."""

    async def _handle_webhook(
        hass: HomeAssistant, wh_id: str, request: web.Request
    ) -> web.Response:
        event_type = request.query.get("event", "up").lower()
        try:
            payload = await request.json()
        except ValueError:
            return web.Response(status=400, text="Invalid JSON payload")

        if not isinstance(payload, dict):
            return web.Response(status=400, text="Expected JSON object")

        dispatch_chirpstack_event(hass, entry, event_type, payload)
        return web.Response(status=200, text="OK")

    webhook.async_register(
        hass,
        DOMAIN,
        f"ChirpStack ({entry.title})",
        webhook_id,
        _handle_webhook,
    )


def async_unregister_hub_webhook(hass: HomeAssistant, webhook_id: str | None) -> None:
    """Unregister the ChirpStack HTTP webhook if registered."""
    if webhook_id:
        webhook.async_unregister(hass, webhook_id)


async def async_subscribe_hub_mqtt(
    hass: HomeAssistant,
    entry: ConfigEntry[HubRuntimeData],
) -> Any:
    """Subscribe to ChirpStack MQTT topics via HA's MQTT integration when enabled."""
    if not entry.options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT):
        return None

    if "mqtt" not in hass.config.components:
        _LOGGER.warning(
            "ChirpStack hub %s has MQTT telemetry enabled, but Home Assistant's MQTT integration is not loaded",
            entry.title,
        )
        return None

    from homeassistant.components import mqtt

    topic = str(
        entry.options.get(CONF_MQTT_TOPIC_PREFIX, DEFAULT_MQTT_TOPIC_PREFIX)
    ).strip()
    if not topic:
        topic = DEFAULT_MQTT_TOPIC_PREFIX

    @callback
    def _mqtt_message_received(msg: Any) -> None:
        # Topic format: application/<app_id>/device/<dev_eui>/event/<event_type>
        parts = str(msg.topic).split("/")
        event_type = parts[-1].lower() if parts else "up"
        try:
            raw_payload = (
                msg.payload.decode("utf-8")
                if isinstance(msg.payload, (bytes, bytearray))
                else str(msg.payload)
            )
            payload = json.loads(raw_payload)
        except (UnicodeDecodeError, ValueError):
            _LOGGER.debug("Ignoring non-JSON ChirpStack MQTT message on %s", msg.topic)
            return

        if isinstance(payload, dict):
            dispatch_chirpstack_event(hass, entry, event_type, payload)

    return await mqtt.async_subscribe(hass, topic, _mqtt_message_received)
