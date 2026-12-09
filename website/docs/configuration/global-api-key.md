---
sidebar_position: 1
title: Global API Key Setup
---

# Global API Key Setup

Using a **Global API Key** is the fastest way to connect ChirpStack when you have global administrator access. Home Assistant will automatically discover all tenants on the server.

## Step 1: Create a Global API Key in ChirpStack v4

1. Log in to your ChirpStack v4 Web UI as an administrator.
2. In the left sidebar under **Network Server**, click **API keys**.
3. Click **Add API key**, give it a name (e.g., `Home Assistant Global`), and submit.
4. Copy the generated JWT token immediately (ChirpStack only displays it once).

## Step 2: Add the ChirpStack Hub in Home Assistant

1. Go to **Settings → Devices & Services → + Add Integration**.
2. Search for **ChirpStack** and select it.
3. Fill in the server details:
   - **Host**: Hostname or IP address of your ChirpStack server (e.g., `chirpstack.local` or `192.168.68.102`). *Do not include `http://` or `https://`.*
   - **gRPC Port**: Port where ChirpStack listens (default `8080`, or your custom port like `8083`).
   - **Use TLS**: Check if your ChirpStack endpoint uses HTTPS/TLS; uncheck for plaintext gRPC on a local network.
   - **Verify SSL certificate**: Keep enabled for valid certificates; uncheck only for self-signed certificates.
   - **Authentication mode**: Select **Global API Key**.
   - **Hub name (optional)**: Friendly name such as `Home ChirpStack` (defaults to `ChirpStack (host:port)`).
4. On the next screen, paste your **Global API Key**.
5. Home Assistant calls `TenantService.List` to discover all tenants and presents a multi-select dropdown.
6. Select one or more tenants to monitor and click **Submit**.

## Step 3: Add More Tenants to the Same Hub Later

You can add additional tenants to the **same ChirpStack Hub** at any time:

1. Open **Settings → Devices & Services → ChirpStack**.
2. Click on your ChirpStack Hub entry.
3. Click **Add Tenant**.
4. Select any remaining unconfigured tenant from the dropdown (already-added tenants are automatically filtered out).
5. Optionally supply a tenant-specific API key override, or leave it blank to inherit the hub's Global API Key.
6. Click **Submit** — the new tenant, its applications, and all its devices appear immediately inside the same hub.
