---
sidebar_position: 6
title: Automation Blueprints
---

# Home Assistant Automation Blueprints

Import these ready-to-use blueprints into Home Assistant with one click:

## 1. LoRaWAN Device Offline Alert
Notifies you when any ChirpStack LoRaWAN device stays offline (`Connectivity = off`) for a configurable duration.

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fnarioinc%2Fha-chirpstack%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fchirpstack%2Fdevice_offline_alert.yaml)

## 2. LoRaWAN Low Battery Alert
Sends a notification when a device's Battery sensor (either LoRaWAN MAC `DevStatus` or decoded `battery_pct`) drops below your threshold.

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fnarioinc%2Fha-chirpstack%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fchirpstack%2Flow_battery_alert.yaml)

## 3. LoRaWAN Multi-Button Remote Mapper
Maps up to 4 buttons on a LoRaWAN remote (reading `object.button_id` from `chirpstack_uplink` events) directly to Home Assistant actions.

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fnarioinc%2Fha-chirpstack%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fchirpstack%2Fremote_button_mapper.yaml)
