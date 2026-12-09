---
sidebar_position: 2
title: Installation
---

# Installation

Choose the installation method that matches your Home Assistant version.

## Prerequisites

Before installing, confirm that:

1. You are running **Home Assistant `2025.2.0` or newer**.
2. You have a reachable **ChirpStack v4** server with its **gRPC API** accessible from your Home Assistant host (ChirpStack v4 serves both Web UI and gRPC on the same port—commonly `8080`, or a custom port such as `8083`).
3. You have either:
   - A **Global API Key** (created under *API Keys* in the ChirpStack Web UI as a global admin), **or**
   - A **Tenant UUID** and **Tenant API Key** (created under *Tenants → [Your Tenant] → API Keys*).

---

## Method 1: Home Assistant Marketplace (`2026.11+`) — Recommended

Starting with **Home Assistant 2026.11**, HACS is integrated directly into Home Assistant Core as the built-in **Marketplace**.

1. In Home Assistant, navigate to **Settings → Marketplace**.
2. If this is your first time using the Marketplace, review and accept the community content notice.
3. Open the **⋮** menu (top right) and select **Custom repositories**.
4. Add the repository details:
   - **Repository**: `https://github.com/narioinc/ha-chirpstack`
   - **Category**: `Integration`
5. Click **Add**, then search for **ChirpStack** in the Marketplace.
6. Click **ChirpStack** → **Download** and confirm the latest release.
7. **Restart Home Assistant** (*Settings → System → Restart*).
8. Proceed to [Configuration (Global API Key)](./configuration/global-api-key) or [Configuration (Tenant API Key)](./configuration/tenant-api-key).

---

## Method 2: HACS (`2025.2` – `2026.10`)

If you are running Home Assistant `2025.2.0` through `2026.10.x` with standalone HACS installed:

1. Open **HACS** from the Home Assistant sidebar.
2. Click the **⋮** menu in the top-right corner and choose **Custom repositories**.
3. Enter:
   - **Repository**: `https://github.com/narioinc/ha-chirpstack`
   - **Category**: `Integration`
4. Click **Add**.
5. Find **ChirpStack** in HACS, open it, and click **Download**.
6. **Restart Home Assistant** so Home Assistant loads the new custom integration.
7. Go to **Settings → Devices & Services → + Add Integration → ChirpStack**.

---

## Method 3: Manual Installation

If you prefer to install manually (or for local development/testing):

1. Download the latest release archive (or clone the repository):
   ```bash
   git clone https://github.com/narioinc/ha-chirpstack.git
   ```
2. Copy the `custom_components/chirpstack` directory into your Home Assistant configuration directory:
   ```bash
   cp -r ha-chirpstack/custom_components/chirpstack /config/custom_components/
   ```
   Your directory structure should look like:
   ```text
   /config/
   └── custom_components/
       └── chirpstack/
           ├── __init__.py
           ├── api.py
           ├── binary_sensor.py
           ├── config_flow.py
           ├── const.py
           ├── coordinator.py
           ├── diagnostics.py
           ├── entity.py
           ├── manifest.json
           ├── models.py
           ├── sensor.py
           ├── strings.json
           └── translations/
               └── en.json
   ```
3. **Restart Home Assistant**.
4. Home Assistant will automatically install the required Python packages (`chirpstack-api` and `grpcio`) on startup.
5. Go to **Settings → Devices & Services → + Add Integration** and search for **ChirpStack**.

---

## Verifying Connectivity Before Setup

If your ChirpStack server is behind a reverse proxy (Nginx, Traefik, Caddy), make sure **HTTP/2 gRPC pass-through** is enabled on the proxy, or connect directly to ChirpStack's gRPC host and port (for example, `192.168.1.50` port `8080` with **Use TLS** unchecked for local LAN HTTP/2 plaintext gRPC).
