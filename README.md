# ChirpStack Integration for Home Assistant

[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2025.2%2B%20%7C%202026.11%2B%20Marketplace-41BDF5?logo=home-assistant)](https://www.home-assistant.io/)
[![ChirpStack v4](https://img.shields.io/badge/ChirpStack-v4%20gRPC-1a73e8)](https://www.chirpstack.io/)
[![Documentation](https://img.shields.io/badge/Docs-GitHub%20Pages-success)](https://narioinc.github.io/ha-chirpstack/)

A full-featured **ChirpStack v4** LoRaWAN integration for Home Assistant.

📖 **Full Documentation (GitHub Pages):** [https://narioinc.github.io/ha-chirpstack/](https://narioinc.github.io/ha-chirpstack/)

---

## Features (Phase 1)

- **Global API Key & Tenant API Key Support**
  - Authenticate with a **Global API Key** to automatically discover all tenants on your ChirpStack v4 server and select which ones to add.
  - Or authenticate with a **Tenant UUID + Tenant-scoped API Key** for least-privilege access.
- **Multi-Tenant Inside One Hub**
  - Powered by Home Assistant's native **Config Subentries** (`2025.2+`).
  - Add additional tenants from the same ChirpStack server directly inside the **same ChirpStack Hub**—whether your hub uses a Global API Key or individual Tenant API Keys.
- **Multi-Hub Support**
  - Connect multiple independent ChirpStack v4 servers (e.g., home, office, staging, lab), each as its own hub with isolated device identifiers.
- **All Devices Pop Up — Online, Offline, or Never Seen**
  - Automatically discovers every application and every registered LoRaWAN device under each configured tenant using paginated async gRPC (`grpc.aio`).
  - Devices that are offline or have never transmitted still appear immediately with `Connectivity = Disconnected (off)` instead of disappearing or going `unavailable`.
- **Clean Device Registry Topology**
  - `ChirpStack Server Hub → Tenant → Application → LoRaWAN Device` linked via `via_device`.
  - Dynamic synchronization: new devices appear automatically on poll; renamed, moved, and deleted devices stay in sync.
- **Home Assistant Marketplace (`2026.11+`) & HACS (`2025.2`–`2026.10`) Compatible**

---

## Quick Installation

### Option 1: Home Assistant Marketplace (`2026.11+`)
1. Open **Settings → Marketplace** in Home Assistant.
2. Click **⋮ → Custom repositories** and add `https://github.com/narioinc/ha-chirpstack` with category **Integration**.
3. Search for **ChirpStack**, click **Download**, and **Restart Home Assistant**.

### Option 2: HACS (`2025.2` – `2026.10`)
1. Open **HACS → ⋮ → Custom repositories**.
2. Add `https://github.com/narioinc/ha-chirpstack` as category **Integration**.
3. Search for **ChirpStack**, click **Download**, and **Restart Home Assistant**.

### Option 3: Manual Installation
```bash
git clone https://github.com/narioinc/ha-chirpstack.git
cp -r ha-chirpstack/custom_components/chirpstack /config/custom_components/
```
Restart Home Assistant afterwards.

For detailed step-by-step screenshots, TLS/reverse-proxy notes, and troubleshooting, see the [Installation Guide](https://narioinc.github.io/ha-chirpstack/installation).

---

## Configuration Overview

1. Go to **Settings → Devices & Services → + Add Integration → ChirpStack**.
2. Enter your ChirpStack v4 **Host** (e.g., `192.168.68.102`), **gRPC Port** (default `8080`), and **TLS** settings.
3. Choose your authentication mode:
   - **Global API Key**: Paste your global key → select one or more discovered tenants.
   - **Tenant API Key**: Paste your **Tenant UUID** and **Tenant API Key**.
4. **Add more tenants to the same hub**: Open your ChirpStack Hub card → click **Add Tenant**.
5. **Add another ChirpStack server**: Click **+ Add Integration → ChirpStack** again with the second server's host and port.

---

## Entities Created (Phase 1)

### Per LoRaWAN Device
| Entity | Platform | Device Class / Unit | Category | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Connectivity** | `binary_sensor` | `connectivity` | Primary | `on` = online, `off` = offline or never seen. Includes `dev_eui`, `application_id`, `application_name`, `tenant_id`, `tenant_name`, `device_profile_name`, `description`, `tags`. |
| **Last seen** | `sensor` | `timestamp` | Diagnostic | UTC timestamp of last uplink (`unknown` if never seen). |
| **Battery** | `sensor` | `battery` (`%`) | Primary | Battery level from ChirpStack `device_status`. |
| **Link margin** | `sensor` | `signal_strength` (`dB`) | Diagnostic | Demodulation SNR margin from `device_status`. |
| **External power** | `binary_sensor` | `power` | Diagnostic | `on` if externally powered, `off` if battery-powered. |

### Per Application & Tenant
- **Application → Devices** (`sensor`, diagnostic): Total devices + `online_count` / `offline_count` attributes.
- **Tenant → Applications** (`sensor`, diagnostic): Total applications in the tenant.
- **Tenant → Devices** (`sensor`, diagnostic): Total devices across all applications + `online_count` / `offline_count`.

---

## Roadmap

- **Phase 1 (Implemented)**: ChirpStack v4 gRPC client, Global & Tenant API Keys, multi-tenant subentries, multi-hub, full online/offline device discovery & baseline entities.
- **Phase 2**: Real-time uplinks & decoded payload sensors via MQTT / HTTP webhook integration.
- **Phase 3**: Downlink queuing services (`chirpstack.enqueue_downlink`) & LoRaWAN event triggers.
- **Phase 4**: ChirpStack Gateway discovery and network health monitoring.

See [docs/PHASE1_DESIGN.md](docs/PHASE1_DESIGN.md) for technical architecture details.
