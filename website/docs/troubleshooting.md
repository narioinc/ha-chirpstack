---
sidebar_position: 5
title: Troubleshooting
---

# Troubleshooting

## Common Errors

### `Could not connect to the ChirpStack gRPC server`
- Verify the **Host** does not include `http://` or `https://` (use `192.168.68.102`, not `http://192.168.68.102`).
- Verify the **gRPC Port** matches your ChirpStack server port (default `8080`, or custom such as `8083`).
- If connecting to a local HTTP ChirpStack server, **uncheck Use TLS**.
- If ChirpStack sits behind Nginx/Traefik/Caddy, verify gRPC (HTTP/2) proxying is enabled on that route.

### `This API key cannot list tenants`
- You selected **Global API Key** mode, but pasted a **Tenant-scoped API Key**.
- Either generate a Global API Key under *Network Server → API keys* in ChirpStack, or switch **Authentication mode** to **Tenant API Key** and provide the Tenant UUID.

### `Authentication failed` / Repair Issue for a Tenant
- If a **Global API Key** expires or is revoked, Home Assistant automatically triggers a **Reauthentication** prompt on the Hub.
- If a **Tenant-specific API Key** expires, Home Assistant raises a **Repair Issue** identifying the tenant while other tenants on the hub continue operating. Open that tenant subentry's **⋮ → Reconfigure** to enter a new key.

### Battery or Link Margin Shows `Unknown`
- LoRaWAN devices only report battery and link margin when ChirpStack receives a MAC `DevStatusAns` frame from the device. Devices that have never joined, or whose Device Profile has device-status requests disabled, will report `Unknown` for these diagnostic sensors while `Connectivity` and `Last seen` continue to work normally.

## Downloading Diagnostics

To inspect what the integration sees (with all API keys automatically redacted):
1. Go to **Settings → Devices & Services → ChirpStack**.
2. Open your ChirpStack Hub.
3. Click **⋮ → Download diagnostics**.
