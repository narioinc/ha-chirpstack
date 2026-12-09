---
sidebar_position: 4
title: Entities & Devices
---

# Entities & Devices

## Device Registry Hierarchy

The integration mirrors ChirpStack's exact structure inside Home Assistant using `via_device` links:

```text
ChirpStack Hub (Server)
└── Tenant: Primary Tenant
    ├── App: Smart Sensors
    │   ├── Kitchen Temp (Online)
    │   ├── Garage Door (Offline)
    │   └── New Provisioned Node (Never Seen)
    └── App: Empty App
```

## Online, Offline, and Never-Seen Devices

**Every device registered in ChirpStack appears in Home Assistant**, regardless of its current radio state:

- **Online device**: Seen within `max(5 min, uplink_interval × multiplier)` (or within the fallback timeout if `uplink_interval` is unset). `Connectivity` is **`Connected` (`on`)**.
- **Offline device**: Last seen older than the threshold. `Connectivity` is **`Disconnected` (`off`)**—the entity stays **available** so you can trigger offline alerts and automations reliably.
- **Never-seen device**: Provisioned in ChirpStack with no `last_seen_at` yet. Appears immediately with `Connectivity = Disconnected (off)` and `Last seen = Unknown`.
- **Server unreachable**: Entities only become `Unavailable` if the ChirpStack gRPC server itself cannot be reached or authentication fails.

## Entity Reference

### Per LoRaWAN Device

| Entity | Platform | Device Class / Unit | Category | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Connectivity** | `binary_sensor` | `connectivity` | Primary | `on` when online, `off` when offline or never seen. Includes attributes: `dev_eui`, `application_id`, `application_name`, `tenant_id`, `tenant_name`, `device_profile_id`, `device_profile_name`, `description`, `tags`. |
| **Last seen** | `sensor` | `timestamp` | Diagnostic | UTC timestamp of the last uplink/packet (`unknown` if never seen). |
| **Battery** | `sensor` | `battery` (`%`) | Primary | Device battery percentage from ChirpStack `device_status` (`unknown` when unavailable or externally powered). |
| **Link margin** | `sensor` | `signal_strength` (`dB`) | Diagnostic | Demodulation SNR margin (`-32` to `32` dB) from LoRaWAN `DevStatusAns`. |
| **External power** | `binary_sensor` | `power` | Diagnostic | `on` if externally powered, `off` if battery-powered, `unknown` if no status received. |

### Per Application & Tenant (Diagnostic)

| Level | Entity | Platform | Description |
| :--- | :--- | :--- | :--- |
| **Application** | **Devices** | `sensor` | Total devices in the application; attributes include `online_count`, `offline_count`, `application_id`. |
| **Tenant** | **Applications** | `sensor` | Total applications in the tenant. |
| **Tenant** | **Devices** | `sensor` | Total devices across all applications in the tenant; attributes include `online_count`, `offline_count`, `tenant_id`. |
