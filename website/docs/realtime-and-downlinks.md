---
sidebar_position: 5
title: Real-Time Telemetry & Downlinks
---

# Real-Time Telemetry, Downlinks & Gateways

## Phase 2: Real-Time Telemetry (Webhook & MQTT)

While gRPC polling keeps device lists, offline status, and gateways synchronized, enabling **real-time telemetry** delivers instant uplink updates, RF signal metrics (**RSSI**, **SNR**, **Frame Counter**), **dynamic decoded payload entities**, and **GPS `device_tracker`** entities.

### Option A: Built-in HTTP Webhook (Zero Extra Broker Needed)
Every ChirpStack Hub automatically registers a unique Home Assistant webhook endpoint:
1. Open **Settings → Devices & Services → ChirpStack → [Your Hub] → Configure**.
2. Copy the webhook path shown at the top of the options dialog:
   ```text
   /api/webhook/<your-hub-webhook-id>
   ```
3. In ChirpStack v4, open your Application → **Integrations** → **HTTP** → **Add**:
   - **Payload encoding**: `JSON`
   - **Event endpoint URL(s)**: `http://<your-ha-host>:8123/api/webhook/<your-hub-webhook-id>`
4. ChirpStack automatically appends `?event=up`, `?event=join`, `?event=status`, etc.

### Option B: Home Assistant MQTT Integration
If Home Assistant already connects to the same MQTT broker as ChirpStack:
1. Open **Settings → Devices & Services → ChirpStack → [Your Hub] → Configure**.
2. Enable **Subscribe to real-time ChirpStack events via Home Assistant MQTT**.
3. Keep the default topic pattern `application/+/device/+/event/+` (or customize your prefix).
4. Click **Submit**.

### Dynamic Decoded Payload Entities
When ChirpStack decodes a LoRaWAN payload into the JSON `object` field:
- **Numeric fields** (`temperature`, `humidity`, `pressure`, `voltage`, `co2`, `illuminance`, etc.) automatically create `sensor` entities with inferred `device_class` and units.
- **Boolean fields** (`door_open`, `motion`, `leak`, `tamper`, etc.) automatically create `binary_sensor` entities.
- **GPS coordinates** (`latitude`/`longitude` or `lat`/`lon`/`lng`, top-level or nested under `gps`/`location`) automatically create a `device_tracker` entity.

### Home Assistant Automation Events
| Event | Triggered When | Key Payload Fields |
| :--- | :--- | :--- |
| `chirpstack_uplink` | Device sends an uplink (`up`) | `dev_eui`, `device_name`, `f_cnt`, `f_port`, `dr`, `object`, `data` |
| `chirpstack_join` | Device joins the network (`join`) | `dev_eui`, `device_name`, `dev_addr` |
| `chirpstack_status` | Device status received (`status`) | `dev_eui`, `battery_level`, `margin`, `external_power_source` |
| `chirpstack_event` | `ack`, `txack`, `log`, or other events | `dev_eui`, `event_type`, `payload` |

---

## Phase 3: Downlink Control Services & Buttons

### `chirpstack.enqueue_downlink`
Enqueue a raw hex, Base64, or codec-encoded JSON downlink frame to any LoRaWAN device:

```yaml
service: chirpstack.enqueue_downlink
data:
  dev_eui: "0102030405060708"
  f_port: 2
  confirmed: true
  payload_hex: "01ff"
```

Or using your ChirpStack device profile's JSON codec encoder:

```yaml
service: chirpstack.enqueue_downlink
data:
  device_id: "<home-assistant-device-id>"
  f_port: 3
  json_object:
    relay: true
```

### `chirpstack.flush_queue` & Flush Button
- Call `chirpstack.flush_queue` with `dev_eui` or `device_id`, **or**
- Press the **Flush downlink queue** button entity directly on any LoRaWAN device page.

---

## Phase 4: LoRaWAN Gateways

Every gateway visible under each configured tenant is discovered automatically via `GatewayService.List` and linked under its Tenant (`Hub → Tenant → Gateway`):
- **Connectivity** (`binary_sensor`): `on` when ChirpStack reports `ONLINE`, `off` when `OFFLINE` or `NEVER_SEEN`.
- **Last seen** (`sensor`, diagnostic timestamp).
- **Location** (`device_tracker`): automatically created when the gateway has non-zero GPS coordinates configured in ChirpStack.
- **Tenant → Gateways** (`sensor`, diagnostic summary with `online_count` and `offline_count`).
