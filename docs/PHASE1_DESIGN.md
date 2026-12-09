# Home Assistant ChirpStack Integration — Phase 1 Design & Implementation Plan

## 1. Overview & Goals

This document defines the architecture, user flows, compatibility targets, data model, and implementation plan for **Phase 1** of the **ChirpStack (`chirpstack`)** custom integration for Home Assistant.

### Phase 1 Objectives
1. **ChirpStack v4 Support**: Target ChirpStack v4's official gRPC API (`chirpstack-api` v4).
2. **Flexible Authentication**: Support both **Global API Keys** (automatic tenant discovery) and **Tenant-scoped API Keys** (paired with a Tenant ID).
3. **Multi-Tenant under One Hub**: Use Home Assistant's native **Config Subentries** so additional tenants from the same ChirpStack server appear directly inside the **same ChirpStack Hub**.
4. **Multi-Hub Support**: Allow adding multiple independent ChirpStack servers (e.g., production, staging, remote site), each as its own hub.
5. **Full Device Visibility (Online & Offline)**: Discover and register **all** devices under each configured tenant and its applications—whether online, offline, or never seen.
6. **Modern HA & Marketplace Compatibility (`2025.2+` → `2026.11+`)**:
   - **Minimum Home Assistant version: `2025.2.0`** (clean modern HA APIs with no 2024.x legacy shims; supports HACS on `2025.2`–`2026.10`).
   - **Full forward compatibility with Home Assistant `2026.11+`** (where HACS is integrated into Home Assistant Core as the built-in **Marketplace**).

---

## 2. Target Platform & Version Compatibility

| Component | Target / Choice | Rationale |
| :--- | :--- | :--- |
| **ChirpStack Version** | ChirpStack v4 (gRPC API) | Official v4 API surface; UUID-based IDs (`tenant_id`, `application_id`) and EUI-64 `dev_eui`. |
| **Transport** | Async gRPC (`grpc.aio`) via `chirpstack-api>=4.0.0,<5.0.0` | Non-blocking asyncio; supports TLS (`secure_channel`) and plaintext (`insecure_channel`). Avoids rigid `grpcio`/`protobuf` pins that could conflict across HA releases. |
| **Home Assistant Range** | `2025.2.0` through `2026.11+` | Unlocks native `ConfigSubentryFlow`, clean `OptionsFlow` (auto `self.config_entry`), `entry.runtime_data`, and native reconfigure helpers without legacy workarounds. |
| **Integration Domain** | `chirpstack` | Custom component under `custom_components/chirpstack/`. |

### 2.1 Modern HA API Standards (`2025.2+` → `2026.11+`)

- **Native Config Subentries (`ConfigSubentryFlow`)**: First-class multi-tenant management inside each ChirpStack Hub (`async_get_supported_subentry_types`).
- **Clean `OptionsFlow` (HA 2025.12+ Ready)**: No custom `__init__` and no `self.config_entry = ...` assignment; relies on `OptionsFlow`'s built-in `self.config_entry` property (available since `2024.12`, mandatory in `2025.12+`).
- **`ConfigEntry.runtime_data`**: Typed runtime container (`ChirpStackHubRuntimeData`) on the `ConfigEntry` (no `hass.data[DOMAIN]`).
- **Native Reconfigure / Reauth Helpers**: Uses `self._get_reconfigure_entry()`, `self._get_reauth_entry()`, and `self.async_update_reload_and_abort()`.
- **Non-Blocking SSL**: Uses `homeassistant.util.ssl.get_default_context()` (or executor job for custom CA bundles).
- **Modern Enum Constants Only**: `SensorDeviceClass`, `BinarySensorDeviceClass`, `EntityCategory`, `DeviceEntryType.SERVICE`, `PERCENTAGE`, `SIGNAL_STRENGTH_DECIBELS`.
- **Platform Forwarding**: Uses `await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)`.

### 2.2 HACS & Home Assistant 2026.11+ Marketplace Packaging

Home Assistant `2026.11` merged HACS into Core as **Settings → Marketplace**, which continues to rely on `hacs.json` and `manifest.json`:

- **`hacs.json`** (repository root):
  ```json
  {
    "name": "ChirpStack",
    "content_in_root": false,
    "homeassistant": "2025.2.0",
    "render_readme": true
  }
  ```
- **`custom_components/chirpstack/manifest.json`**:
  - Includes required Marketplace/HACS keys: `domain`, `name`, `version` (kept in sync with GitHub release tags), `documentation`, `issue_tracker`, `codeowners`, `config_flow: true`, `integration_type: "hub"`, `iot_class: "local_polling"`, and `requirements`.

---

## 3. Hub, Tenant & Device Architecture

### 3.1 Config Entry vs. Config Subentry Mapping

```mermaid
flowchart TD
    HA["Home Assistant"]
    H1["ConfigEntry: ChirpStack Hub A (cs-prod.local:8080)"]
    H2["ConfigEntry: ChirpStack Hub B (cs-lab.local:8080)"]

    T1["ConfigSubentry (tenant): Tenant Alpha"]
    T2["ConfigSubentry (tenant): Tenant Beta"]
    T3["ConfigSubentry (tenant): Lab Tenant"]

    A1["App: Smart Metering"]
    A2["App: Environmental"]
    D1["Device: Sensor 01 (Online)"]
    D2["Device: Sensor 02 (Offline / Never Seen)"]

    HA --> H1
    HA --> H2
    H1 --> T1
    H1 --> T2
    H2 --> T3
    T1 --> A1
    T1 --> A2
    A1 --> D1
    A1 --> D2
```

- **ChirpStack Server Hub = `ConfigEntry`**
  - Unique ID: normalized `{host}:{port}` (prevents duplicate hubs for the same server while allowing unlimited distinct ChirpStack servers).
  - Stored data (`config_entry.data`):
    - `host`, `port`, `use_tls`, `verify_ssl`, `hub_name`
    - `auth_mode`: `"global"` or `"tenant"`
    - `api_key`: Hub-level Global API Key (present when `auth_mode == "global"`, `None` otherwise)
  - Stored options (`config_entry.options`):
    - `scan_interval` (seconds, default `60`)
    - `offline_multiplier` (float, default `2.0`, applied to `DeviceProfile.uplink_interval`)
    - `offline_fallback_hours` (int, default `24`, used when `uplink_interval` is `0`/unset)
- **Tenant = `ConfigSubentry` (`subentry_type="tenant"`)**
  - Lives directly **inside** the parent ChirpStack Hub in Home Assistant (*Settings → Devices & Services → ChirpStack → [Hub] → Add Tenant*).
  - Unique ID: `tenant_id` (UUID, prevents adding the same tenant twice to the same hub).
  - Stored data (`subentry.data`):
    - `tenant_id` (UUID)
    - `tenant_name` (string)
    - `api_key` (optional tenant-specific API key; `None` when inheriting the hub's Global API Key)
  - **Key Resolution Rule**: For any tenant API call, use `subentry.data["api_key"]` if present; otherwise fall back to `config_entry.data["api_key"]`.

> **Why this supports every auth combination seamlessly:**
> - **Global-key hub**: User enters the global key once on the hub, picks initial tenant(s), and can add more tenants anytime via **Add Tenant** from a dropdown populated via `TenantService.List`—no extra keys required.
> - **Tenant-key hub**: User connects the hub with a Tenant ID + Tenant API Key (creating the hub + its first tenant subentry). Later, they click **Add Tenant** on the **same hub** and enter another Tenant ID + Tenant API Key. Both tenants appear inside the same ChirpStack Hub.
> - **Upgradeable**: A tenant-key hub can be reconfigured to add a global key later without losing existing tenant subentries or entities.

### 3.2 Home Assistant Device Registry Hierarchy

Every level is linked via `via_device` so Home Assistant displays the full topology cleanly:

| Level | HA Device Identifier | `entry_type` | `via_device` | `config_subentry_id` |
| :--- | :--- | :--- | :--- | :--- |
| **ChirpStack Server Hub** | `(DOMAIN, f"hub_{entry.entry_id}")` | `DeviceEntryType.SERVICE` | `None` | `None` |
| **Tenant** | `(DOMAIN, f"tenant_{entry.entry_id}_{tenant_id}")` | `DeviceEntryType.SERVICE` | Hub | `subentry.subentry_id` |
| **Application** | `(DOMAIN, f"app_{entry.entry_id}_{app_id}")` | `DeviceEntryType.SERVICE` | Tenant | `subentry.subentry_id` |
| **LoRaWAN Device** | `(DOMAIN, f"device_{entry.entry_id}_{dev_eui}")` | Default (physical device) | Application | `subentry.subentry_id` |

- Scoping identifiers with `entry.entry_id` prevents collisions if two ChirpStack hubs (e.g., staging and prod) register the same DevEUI or cloned UUIDs.
- Binding Tenant, Application, and LoRaWAN devices to `subentry.subentry_id` means deleting a tenant subentry in the HA UI automatically cleans up all of that tenant's devices and entities.

---

## 4. ChirpStack v4 API Usage & Auth Behavior

### 4.1 Permission Matrix

| gRPC Call | Global API Key | Tenant API Key | Used For |
| :--- | :--- | :--- | :--- |
| `TenantService.List` | Allowed | Denied (`PERMISSION_DENIED` / `UNAUTHENTICATED`) | Discovering all tenants on the server |
| `TenantService.Get(id)` | Allowed (any tenant) | Allowed (own tenant only) | Validating a specific tenant ID & fetching tenant name |
| `ApplicationService.List(tenant_id)` | Allowed | Allowed (own tenant) | Listing all applications in a tenant |
| `DeviceService.List(application_id)` | Allowed | Allowed (own tenant) | Listing all devices (online & offline) in an application |
| `DeviceProfileService.Get(id)` | Allowed | Allowed (own tenant) | Fetching `uplink_interval` for online/offline threshold |

### 4.2 Pagination Requirement
ChirpStack v4 `List` RPCs require an explicit `limit` and paginate using `offset` until `total_count` is reached. The client will implement a shared async paginator:
- Page size: `limit = 100`
- Loop while `len(results) < response.total_count`, incrementing `offset += limit`.
- Applied to `TenantService.List`, `ApplicationService.List`, and `DeviceService.List`.

### 4.3 Fields Retrieved per Device (`DeviceListItem`)
From `DeviceService.List`, each `DeviceListItem` provides:
- `dev_eui` (EUI-64 hex string, canonical hardware ID)
- `name`, `description`
- `device_profile_id`, `device_profile_name`
- `created_at`, `updated_at`, `last_seen_at` (`google.protobuf.Timestamp`, unset if never seen)
- `device_status`:
  - `margin` (`int32`, demodulation SNR in dB, `-32..32`)
  - `external_power_source` (`bool`)
  - `battery_level` (`float`, percentage; `-1` when unavailable)
- `tags` (`map<string, string>`)

---

## 5. User Flows (Config Flow, Subentry Flow & Options Flow)

### 5.1 Adding a ChirpStack Server Hub (`ChirpStackConfigFlow`)

1. **Step 1 — Server & Auth Type (`user`)**
   - Fields:
     - `host` (e.g., `chirpstack.example.com`)
     - `port` (default: `8080`)
     - `use_tls` (bool, default: `True`)
     - `verify_ssl` (bool, default: `True`)
     - `auth_mode`: selector (`Global API Key` | `Tenant API Key`)
     - `hub_name` (optional display name; defaults to `host:port`)
2. **Step 2a — If `Global API Key` (`auth_global`)**
   - Field: `api_key` (password input).
   - Validation: Call `TenantService.List(limit=100)`.
     - On `UNAUTHENTICATED` / `PERMISSION_DENIED` → show `invalid_auth` (noting that tenant keys require Tenant mode).
     - On connection / TLS error → show `cannot_connect`.
   - Proceed to **Step 3 — Select Initial Tenant(s) (`select_tenants`)**:
     - Multi-select dropdown of all discovered tenants (`tenant.name (tenant.id)`).
     - Creates the Hub `ConfigEntry` with `subentries` pre-populated for each selected tenant (via `async_create_entry(..., subentries=[...])`).
3. **Step 2b — If `Tenant API Key` (`auth_tenant`)**
   - Fields:
     - `tenant_id` (UUID string)
     - `api_key` (tenant-scoped API key)
   - Validation: Call `TenantService.Get(id=tenant_id)` and `ApplicationService.List(tenant_id=tenant_id, limit=1)`.
     - Auto-fetches `tenant.name`.
   - Creates the Hub `ConfigEntry` (`auth_mode="tenant"`, `api_key=None`) with 1 initial `tenant` subentry containing `tenant_id`, `tenant_name`, and `api_key`.

### 5.2 Adding / Reconfiguring a Tenant Inside an Existing Hub (`TenantSubentryFlow`)

Triggered natively from the ChirpStack Hub via **Add Tenant** or **Reconfigure** on a tenant subentry:

- **Add Tenant (`async_step_user`)**:
  - **If parent hub has a Global API Key**:
    1. Call `TenantService.List` using the hub's global key.
    2. Filter out `tenant_id`s already present in `parent_entry.subentries`.
    3. If none remain → abort with `all_tenants_configured`.
    4. Show dropdown of remaining tenants (plus optional custom per-tenant key override).
    5. Create the new `tenant` subentry (`unique_id=tenant_id`).
  - **If parent hub does NOT have a Global API Key (Tenant-key hub)**:
    1. Prompt for `tenant_id` and `api_key`.
    2. Reject duplicates (`already_configured`).
    3. Validate via `TenantService.Get(id=tenant_id)` + `ApplicationService.List(tenant_id=tenant_id, limit=1)`.
    4. Create the new `tenant` subentry (`unique_id=tenant_id`).
- **Reconfigure Tenant (`async_step_reconfigure`)**:
  - Rotate/update a tenant-specific API key or switch between inheriting the hub's global key vs. using a tenant-specific key.

### 5.3 Hub Options, Reconfigure & Reauth
- **Hub Options (`ChirpStackOptionsFlow`)**: Configure `scan_interval`, `offline_multiplier`, and `offline_fallback_hours`.
- **Hub Reconfigure (`async_step_reconfigure`)**: Update `host`, `port`, TLS settings, or rotate/add a Global API Key.
- **Hub Reauth (`async_step_reauth`)**: Triggered automatically if the hub's Global API Key is revoked or expired (`ConfigEntryAuthFailed`).

---

## 6. Online / Offline Semantics & Entity Design

### 6.1 Ensuring ALL Devices Appear (Online and Offline)
- Every `DeviceListItem` returned by `DeviceService.List` is registered in the coordinator state and created as a Home Assistant Device, **even if**:
  - `last_seen_at` is unset (device provisioned in ChirpStack, never joined/transmitted).
  - `last_seen_at` is stale (device offline).
  - `device_status` is empty (no LoRaWAN `DevStatusAns` received yet).
- **Availability Rule**:
  - Entities remain `available = True` as long as the ChirpStack gRPC API poll for that tenant succeeds.
  - Entities only become `unavailable` if the ChirpStack server is unreachable or authentication fails.
  - An offline LoRaWAN device reports **Connectivity = `Disconnected` (`off`)**, NOT `unavailable`, allowing reliable offline-device alerts and dashboards.

### 6.2 Determining Online vs. Offline
1. If `last_seen_at` is `None` → **Offline (`False`)**.
2. Otherwise, compute `age = now_utc - last_seen_at`:
   - If the device's `DeviceProfile` defines `uplink_interval > 0`, use `threshold = max(300s, uplink_interval * offline_multiplier)`.
   - Otherwise, fall back to `offline_fallback_hours` (default `24h`).
   - Online = `age <= threshold`.

### 6.3 Phase 1 Entities

#### Per LoRaWAN Device
| Platform | Entity Name | Device Class / Unit | Category | Source / Notes |
| :--- | :--- | :--- | :--- | :--- |
| `binary_sensor` | **Connectivity** | `CONNECTIVITY` | Primary | `ON` = online, `OFF` = offline or never seen. Extra attributes: `dev_eui`, `application_id`, `application_name`, `tenant_id`, `tenant_name`, `device_profile_name`, `description`, `tags`. |
| `sensor` | **Last Seen** | `TIMESTAMP` | Diagnostic | `last_seen_at` in UTC (`None` if never seen). |
| `sensor` | **Battery** | `BATTERY` (`%`) | Primary | `device_status.battery_level` when `>= 0`; `None` if unavailable (`-1`) or externally powered. |
| `sensor` | **Link Margin** | `SIGNAL_STRENGTH` (`dB`) | Diagnostic | `device_status.margin` (populated once `device_status` exists). |
| `binary_sensor` | **External Power** | `POWER` | Diagnostic | `device_status.external_power_source`. |

#### Per Application & Tenant (Diagnostic Summary)
| Level | Platform | Entity Name | Category | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Application** | `sensor` | **Devices** | Diagnostic | Total devices in application; attributes: `online_count`, `offline_count`, `application_id`. |
| **Tenant** | `sensor` | **Applications** | Diagnostic | Total applications in tenant. |
| **Tenant** | `sensor` | **Devices** | Diagnostic | Total devices across all applications in tenant (`online_count`, `offline_count`). |

*(Diagnostic count sensors also ensure Tenant and Application service devices remain visible and navigable in the HA UI even if an application currently has 0 devices.)*

---

## 7. Data Synchronization & Coordinator Design

### 7.1 Per-Tenant `DataUpdateCoordinator`
- One `ChirpStackTenantCoordinator(DataUpdateCoordinator)` per configured **Tenant Subentry**, all sharing the hub's single `grpc.aio.Channel`.
- **Failure Isolation**: If one tenant's API key expires, other tenants on the same hub continue updating normally.
- **Polling Cycle** (default `60s`):
  1. `TenantService.Get(tenant_id)` (refreshes tenant name).
  2. Paginate all applications (`ApplicationService.List`).
  3. For each application, paginate all devices (`DeviceService.List`).
  4. Fetch/cache referenced `DeviceProfile` metadata (`uplink_interval`) with a 15-minute TTL cache.
  5. Produce `TenantSnapshot(tenant, applications, devices_by_dev_eui, profiles)`.

### 7.2 Dynamic Registry Reconciliation
On each coordinator refresh:
- **New Devices / Applications**: Dynamically invoke registered `async_add_entities(..., config_subentry_id=subentry.subentry_id)` callbacks so newly provisioned ChirpStack devices appear automatically without restarting HA.
- **Renamed Devices / Applications**: Update names in the HA Device Registry.
- **Moved Devices**: If a device moves between applications within a tenant, update its `via_device_id`.
- **Deleted Devices / Applications**: Remove stale devices from the HA Device Registry after a clean, non-errored poll.

### 7.3 Error Handling
- `UNAUTHENTICATED` / `PERMISSION_DENIED`:
  - On hub global key → raise `ConfigEntryAuthFailed` (triggers HA reauth flow).
  - On tenant-specific key → raise `UpdateFailed` and create a Home Assistant Repair Issue directing the user to reconfigure that tenant subentry's API key.
- `UNAVAILABLE` / `DEADLINE_EXCEEDED`:
  - Raise `UpdateFailed` so HA marks affected entities unavailable and retries with backoff.

---

## 8. Proposed Repository & File Layout

```text
ha-chirpstack/
├── hacs.json                         # HACS & HA 2026.11+ Marketplace metadata (min HA 2025.2.0)
├── README.md
├── pyproject.toml                    # Ruff, pytest, pytest-homeassistant-custom-component
├── docs/
│   └── PHASE1_DESIGN.md              # This specification
├── custom_components/
│   └── chirpstack/
│       ├── __init__.py               # Hub setup, shared gRPC channel, subentry coordinators
│       ├── manifest.json             # HA 2025.2+ & 2026.11+ Marketplace manifest
│       ├── const.py                  # Domain, config keys, subentry type, defaults, errors
│       ├── api.py                    # Async gRPC ChirpStack v4 client (pagination, auth, TLS)
│       ├── models.py                 # Dataclasses: HubRuntimeData, TenantSnapshot, AppData, DeviceData
│       ├── coordinator.py            # ChirpStackTenantCoordinator + dynamic registry sync
│       ├── config_flow.py            # ChirpStackConfigFlow + TenantSubentryFlow + ChirpStackOptionsFlow
│       ├── entity.py                 # Base ChirpStackEntity (device_info, availability, identifiers)
│       ├── binary_sensor.py          # Connectivity & External Power binary sensors
│       ├── sensor.py                 # Last Seen, Battery, Link Margin, App/Tenant count sensors
│       ├── diagnostics.py            # Redacted config & coordinator state dump
│       ├── strings.json              # UI strings for config, config_subentries, options, errors
│       └── translations/
│           └── en.json
└── tests/
    ├── conftest.py                   # Mock gRPC stubs & HA fixtures
    ├── test_api.py                   # Pagination, global vs tenant key, TLS, error mapping
    ├── test_config_flow.py           # Global hub, tenant hub, tenant subentries, multi-hub
    ├── test_coordinator.py           # Sync, online/offline calculation, dynamic add/remove
    └── test_entities.py              # Online, offline, and never-seen device entities
```

---

## 9. Phase 1 Implementation Checklist

1. **Scaffold Integration & Distribution Files**
   - Create `hacs.json` (`homeassistant: "2025.2.0"`), `manifest.json` (Marketplace-ready with `version`, `issue_tracker`, `documentation`, `integration_type: "hub"`), `const.py`, and `pyproject.toml`.
2. **Build Async ChirpStack v4 gRPC Client (`api.py`)**
   - Non-blocking TLS context via `homeassistant.util.ssl.get_default_context()`.
   - Paginated `list_tenants`, `get_tenant`, `list_applications`, `list_devices`, `get_device_profile`.
   - Structured exceptions (`ChirpStackAuthError`, `ChirpStackConnectionError`, `ChirpStackPermissionError`).
3. **Implement Config Flow, Tenant Subentry Flow & Options Flow (`config_flow.py`, `strings.json`)**
   - Global API Key and Tenant API Key hub setup flows (creating initial tenant subentries).
   - Multi-hub uniqueness (`host:port`).
   - `TenantSubentryFlow` for natively adding/reconfiguring tenants inside an existing hub.
   - Clean `ChirpStackOptionsFlow` (no `config_entry` assignment) for hub polling & offline thresholds.
4. **Implement Hub Setup, Per-Tenant Coordinators & Registry Sync (`__init__.py`, `coordinator.py`)**
   - `entry.runtime_data` holding shared gRPC channel and per-subentry coordinators.
   - Full `Hub → Tenant → Application → Device` hierarchy linked to `config_subentry_id` with dynamic add/rename/move/remove reconciliation.
5. **Implement Phase 1 Entities (`entity.py`, `binary_sensor.py`, `sensor.py`)**
   - All online, offline, and never-seen devices appear immediately with accurate connectivity semantics.
6. **Add Diagnostics & Automated Test Suite (`diagnostics.py`, `tests/`)**
   - Tests covering Global key, Tenant key, adding/reconfiguring/removing tenant subentries inside one hub, multi-hub isolation, pagination, and offline/never-seen devices.

---

## 10. Roadmap Beyond Phase 1 (Architectural Compatibility)

- **Phase 2 — Real-Time Telemetry & Decoded Payloads**: Subscribe to ChirpStack's MQTT integration (or HTTP webhook) per hub/tenant to ingest `up`, `join`, `status`, `ack`, `txack`, `log` events in real time and dynamically generate entities from decoded `object` JSON fields (temperature, humidity, GPS `device_tracker`, etc.).
- **Phase 3 — Downlink & Device Control**: HA services (`chirpstack.enqueue_downlink`, `chirpstack.flush_queue`), downlink control entities, and LoRaWAN event triggers (`chirpstack_uplink`, `chirpstack_join`).
- **Phase 4 — Gateways & Network Health**: Discover ChirpStack gateways per tenant (`GatewayService.List`) with online/offline status, last seen, location, and RX/TX packet counters.
