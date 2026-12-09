---
sidebar_position: 6
title: Roadmap
---

# Roadmap

All four planned core phases are now implemented:

- **Phase 1 — Hub, Multi-Tenant & Full Device Discovery (Complete)**:
  - ChirpStack v4 async gRPC client with full pagination.
  - Global API Key and Tenant API Key authentication.
  - Multi-tenant management inside a single ChirpStack Hub (native Config Subentries) and Multi-Hub support.
  - Complete device discovery (online, offline, and never-seen) with `Hub → Tenant → Application → Device` hierarchy.
- **Phase 2 — Real-Time Telemetry & Decoded Payloads (Complete)**:
  - Built-in HTTP Webhook receiver and optional Home Assistant MQTT subscription.
  - Real-time RF diagnostics (**RSSI**, **SNR**, **Frame Counter**), dynamic decoded `object` sensors & binary sensors, GPS `device_tracker` entities, and HA event bus triggers (`chirpstack_uplink`, `chirpstack_join`, `chirpstack_status`, `chirpstack_event`).
- **Phase 3 — Downlink & Device Control (Complete)**:
  - `chirpstack.enqueue_downlink` (hex, Base64, or codec JSON `object`), `chirpstack.flush_queue`, and per-device **Flush downlink queue** button entities.
- **Phase 4 — Gateways & Network Health (Complete)**:
  - Automatic `GatewayService.List` discovery under each tenant with online/offline connectivity, last seen, gateway location `device_tracker`, and tenant gateway count summary sensors.
