# Node B - ESP32-C3

Imported from the supplied smart-energy-guardian-node-b.zip. This is the integrated
LD2410C UART/OUT + BH1750 + ESP-NOW firmware, not the earlier OUT-only step.
Original source and SDK configuration are preserved. No unused key file or build
cache was imported. ESP-NOW uses the unchanged 44-byte schema shared with Node A.

| Function | Configuration in main.c |
|---|---|
| Radar OUT | GPIO 3 |
| Radar UART RX (radar TX to ESP32 RX) | GPIO 6, UART1, 256000 baud, 8N1 |
| BH1750 SDA / SCL | GPIO 4 / GPIO 5 |
| I2C sensor address | Probe 0x23 then 0x5C |
| Publish cadence | 2000 ms |
| ESP-NOW channel | 6 |

Check NODE_A_MAC in main/main.c against the actual Node A STA MAC, and NODE_B_MAC
on Node A against this board. Power/wiring must follow the actual module pinout.
Radar presence is based on parsed UART reports plus freshness; OUT alone is not
proof of an absent person. Invalid/stale sensor data remains unknown downstream.

Build/flash from this directory in an ESP-IDF terminal for ESP32-C3:

    idf.py build
    idf.py -p COM7 flash

COM7 is an example. Do not share Node A build cache/target (ESP32-S3).
See the root README and coreiot/SCHEMA2_MIGRATION.md for the complete runbook.
Hardware UART health, stationary-person detection, lux and ESP-NOW MAC/channel
still require board tests; no board build/flash is claimed by the host tests.
