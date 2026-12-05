# Tuya Local Manager

A Home Assistant integration that lists all your Tuya devices with what local control needs:

| Column | Meaning |
|---|---|
| Device ID | Tuya `devId` / `gwId` |
| Local key | AES key for the LAN protocol (masked, click to reveal or copy) |
| LAN IP | Found from the devices' UDP broadcasts (ports 6666/6667/7000), or set by hand |
| Protocol | 3.1 / 3.3 / 3.4 / 3.5 |
| Local | Result of a real local status query with the key |

You don't need a Tuya IoT developer account. By default the device list and local keys come from Home
Assistant's own **Tuya** integration (Smart Life login). An own Smart Life QR login is the fallback.

Phase 1 is an inventory and diagnostics tool. It creates no entities and controls nothing yet.

## Install

### HACS (custom repository)
HACS → ⋮ → Custom repositories → add this repository URL with category *Integration* → install → restart Home Assistant.

### Manual
Copy `custom_components/tuya_local_manager` into your `/config/custom_components/` and restart.

Then go to **Settings → Devices & services → Add integration → Tuya Local Manager**, choose the source, and open
**Tuya Local** in the sidebar (admin only).

## Using the panel
- **Scan LAN**: listens ~12 s and asks v3.5 devices to announce themselves.
- **Test local / Test all**: connects to TCP 6668 with the local key and reads the DPs. If the version is unknown it tries 3.3, 3.4, 3.5 and 3.1.
- **✎**: set an IP by hand, for example when the device is in another VLAN where broadcasts don't arrive.
- **Export JSON**: a `devices.json` in tinytuya style (id, key, ip, version, DP mapping), usable for tuya-local or localtuya.
- **Copy config**: one device as JSON.

Battery devices such as Wi-Fi temperature sensors sleep most of the time and are rarely reachable locally.

## Notes
- If another local Tuya integration already listens on UDP 6666/6667, discovery may be limited. The panel shows this.
- Local keys change when you re-pair a device in the app. Press *Refresh cloud* when that happens.
- The export and diagnostics contain secrets, although diagnostics redacts the keys.

## Languages
The config flow uses `translations/<lang>.json`. The panel follows your Home Assistant language. It currently
ships English and Dutch, with English as the fallback. To add a language, copy the `en` block in the `I18N` object
at the top of `frontend/tuya-local-manager-panel.js`, add a `translations/<lang>.json`, and open a pull request.
