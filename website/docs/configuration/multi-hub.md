---
sidebar_position: 3
title: Multi-Hub & Options
---

# Multi-Hub Setup & Hub Options

## Adding Multiple ChirpStack Server Hubs

You can connect as many independent ChirpStack v4 servers as you want (for example, a home LAN instance, a remote office server, and a lab server):

1. Go to **Settings → Devices & Services → + Add Integration → ChirpStack**.
2. Enter the new server's **Host** and **gRPC Port** (each hub is uniquely identified by `host:port`).
3. Give it a distinct **Hub name** (e.g., `Office ChirpStack`, `Lab ChirpStack`).
4. Complete the Global or Tenant API Key step.

All device identifiers are scoped to their hub's config entry ID, so even if two ChirpStack servers (such as staging and production) share identical DevEUIs or cloned UUIDs, they will never collide in Home Assistant.

## Hub Options

Click **Configure** on any ChirpStack Hub to tune polling and offline detection:

| Option | Default | Range | Description |
| :--- | :--- | :--- | :--- |
| **Polling interval** | `60` s | `10` – `3600` s | How frequently each tenant polls ChirpStack for applications, devices, and status updates. |
| **Uplink interval multiplier** | `2.0` | `1.0` – `10.0` | Multiplied by a device's `DeviceProfile.uplink_interval` to decide when a device is considered offline (minimum floor: 5 minutes). |
| **Fallback offline timeout** | `24` h | `1` – `720` h | Used when a device's profile does not define an `uplink_interval` (`0`). |

## Reconfiguring a Hub or Tenant

- **Reconfigure Hub**: Open the hub's **⋮** menu → **Reconfigure** to change the server host, port, TLS settings, hub name, or to set/rotate a Global API Key (you can even upgrade a Tenant-key hub to a Global-key hub later).
- **Reconfigure Tenant**: Open a tenant subentry's **⋮** menu → **Reconfigure** to rotate its tenant-specific API key or clear it to inherit the hub's Global API Key.
- **Remove Tenant**: Deleting a tenant subentry automatically removes that tenant's service devices, application devices, LoRaWAN devices, and entities from Home Assistant.
