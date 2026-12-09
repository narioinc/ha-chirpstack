---
sidebar_position: 2
title: Tenant API Key Setup
---

# Tenant API Key Setup

If you do not have a Global API Key—or prefer least-privilege credentials scoped to individual tenants—you can connect using a **Tenant UUID** and **Tenant API Key**.

## Step 1: Get Your Tenant UUID and API Key

1. Log in to your ChirpStack v4 Web UI and select your tenant.
2. Copy the **Tenant UUID** from the browser URL:
   ```text
   http://your-chirpstack:8080/#/tenants/<TENANT-UUID>/...
   ```
   For example: `525493f7-9928-43cf-9725-ed71992d4531`.
3. In the tenant sidebar, click **API keys** → **Add API key**.
4. Name the key (e.g., `Home Assistant Tenant`) and copy the generated JWT token.

:::note Why Tenant UUID is Required
ChirpStack v4 intentionally restricts `TenantService.List` to Global API Keys. A Tenant API Key can only query its own tenant via `TenantService.Get(tenant_id)` and list applications/devices within that tenant.
:::

## Step 2: Add the ChirpStack Hub in Home Assistant

1. Go to **Settings → Devices & Services → + Add Integration → ChirpStack**.
2. Enter your server **Host**, **gRPC Port**, and TLS settings.
3. Set **Authentication mode** to **Tenant API Key**.
4. On the next screen, enter:
   - **Tenant ID (UUID)**: Your tenant UUID.
   - **Tenant API Key**: The tenant-scoped JWT token.
5. Click **Submit**. Home Assistant validates access, fetches the tenant's display name automatically, and creates the ChirpStack Hub with this tenant as its first subentry.

## Step 3: Add Another Tenant to the Same Hub

Even when the hub was created without a Global API Key, you can still add **other tenants from the same ChirpStack server** inside the **same hub**:

1. Open **Settings → Devices & Services → ChirpStack** and open your hub.
2. Click **Add Tenant**.
3. Enter the second tenant's **Tenant ID (UUID)** and its **Tenant API Key**.
4. Click **Submit**.

Both tenants now appear side by side inside the same ChirpStack Hub, each polling independently with its own API key. If one tenant's key expires, the other tenants on the hub continue working without interruption.
