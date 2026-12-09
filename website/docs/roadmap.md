---
sidebar_position: 6
title: Roadmap
---

# Roadmap

This integration is being built in structured phases so each milestone is clean, well-tested, and backward compatible.

- **Phase 1 (Current)**:
  - ChirpStack v4 async gRPC client with full pagination.
  - Global API Key and Tenant API Key authentication.
  - Multi-tenant management inside a single ChirpStack Hub (native Config Subentries) and Multi-Hub support.
  - Complete device discovery (online, offline, and never-seen) with `Hub → Tenant → Application → Device` hierarchy and baseline connectivity/status entities.
- **Phase 2 — Real-Time Telemetry & Decoded Payloads**:
  - Subscribe to ChirpStack's MQTT integration (or HTTP webhook) per hub/tenant for real-time `up`, `join`, `status`, `ack`, `txack`, and `log` events.
  - Automatically create sensors and `device_tracker` entities from decoded LoRaWAN payload JSON (`object`).
- **Phase 3 — Downlink & Device Control**:
  - Home Assistant services (`chirpstack.enqueue_downlink`, `chirpstack.flush_queue`), downlink control entities, and LoRaWAN automation events.
- **Phase 4 — Gateways & Network Health**:
  - Discover ChirpStack gateways per tenant (`GatewayService.List`) with online/offline status, last seen, location, and RX/TX packet counters.
