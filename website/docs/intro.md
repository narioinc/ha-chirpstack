---
slug: /
sidebar_position: 1
title: Introduction
---

# ChirpStack for Home Assistant

A modern, full-featured **ChirpStack v4** LoRaWAN integration for Home Assistant.

Connect one or more ChirpStack v4 servers using either a **Global API Key** or **Tenant-scoped API Keys**, organize multiple tenants inside the same ChirpStack Hub using native Home Assistant subentries, and automatically discover **every** LoRaWAN device under your tenants and applications—online, offline, or never seen.

## Key Capabilities (Phase 1)

- **Global or Tenant API Keys**:
  - Use a **Global API Key** to automatically discover all tenants on your ChirpStack server and select which ones to monitor.
  - Use a **Tenant-scoped API Key + Tenant UUID** when you only have access to specific tenants.
- **Multi-Tenant under One Hub**: Add additional tenants from the same ChirpStack server directly inside the same ChirpStack Hub card in Home Assistant.
- **Multi-Hub Support**: Connect multiple ChirpStack servers (e.g., production, staging, remote sites), each as an independent hub.
- **Complete Device Visibility**: Every registered device pops up in Home Assistant immediately—even if it is currently offline or has never joined/transmitted.
- **Clean Hierarchy**: Automatically builds `Hub → Tenant → Application → LoRaWAN Device` relationships in Home Assistant's Device Registry.
- **Modern HA & Marketplace Ready**: Designed for **Home Assistant 2025.2+** (HACS) and **Home Assistant 2026.11+** (built-in Marketplace).

## Supported Versions

| Component | Minimum / Supported Version |
| :--- | :--- |
| **ChirpStack** | v4.x (gRPC API) |
| **Home Assistant** | `2025.2.0` and newer (including `2026.11+` Marketplace) |
| **Distribution** | Home Assistant Marketplace (`2026.11+`), HACS (`2025.2`–`2026.10`), or Manual |
