# Implementation report - schema 2 from supplied Node A / Node B archives

## Source and backup

Both supplied archives were read before integration. Their original files were
not modified. Source/config/datasets are integrated under iot/firmware/node_a and
iot/firmware/node_b; archive hashes, imported source hashes and the backup path
are recorded in iot/firmware/SOURCE_IMPORT.json. The pre-integration workspace is
saved at backups/before_schema2_20261218T082321Z. Build caches, binaries, embedded
main.zip and an unused key header were excluded. The old workspace had no Git
repository; no commit, cloud import or deployment was performed.

## Changes

- Node A now uses the supplied fan-adapter-v2 detector/bridge and schema 2 exporter.
  The detector algorithm, header, constants and model.json are unchanged from the
  archive after line-ending normalization. All nine raw CSV hashes match model.json.
- Gateway accepts schema 1 and 2, validates v2 model/scope, lower-case labels,
  0-7 transition counts, mean/limit/alarm and buzzer_active. Missing v2 score/threshold
  stays UNKNOWN. It does not synthesize inference or map high_power/unnormal to FAN.
- V2 identity metadata is derived from a valid model result with fan/adapter/no_load
  labels; abnormal labels and transition_count remain visible independently.
- Node A tracks continuous absence on every accepted B packet and exports duration,
  boot ID, sequence, receive age and radar status. B reboot, lost sequence, presence
  or a radar freshness gap resets that history. The 44-byte ESP-NOW format is unchanged.
- Gateway combines this history with monotonic and board uptime evidence for the
  30-second fan-waste alarm. Presence=true clears waste independently of identity;
  unknown identity while absent never becomes FAN. Old MQTT packets and replay logs
  cannot open production alarms. Model/schema/channel changes reset the timer.
- Node A uses rpc_handler.c from the supplied archive; the old second USB reader was
  removed. SEG_CMD/SEG_ACK newline framing, boolean state, IDs and errors are preserved.
  Added request-ID bound and NUL rejection. Only actual correlated device ACK confirms mute.
- Buzzer keeps the supplied continuous alarm behavior, active-low GPIO 8, mute priority.
  Invalid AI now switches it off; an independent watchdog switches it off after 6 seconds
  without a valid update. Muted/active telemetry is read under one mutex.
- Dashboard (45 fields), custom widget bundle, local HTML and Rule Chain were regenerated.
  Alias defaults to SMART_ENERGY_DEMO. ABNORMAL_CONSUMPTION and FAN_ENERGY_WASTE are
  separate alarm types; no fixed 1000 W rule was added. Root RPC routing is preserved by
  the documented import process, not by deploying directly to the user's tenant.
- Updated runbook, MQTT/RPC reference, Node B README and model documentation. The ZIP
  README said 4 transitions, but source/model.json use 3; documentation now follows code.

## Verification completed

- 50 Gateway tests passed, including the exact supplied schema-2 packet, serial partial
  frames, cloud routing, v1 compatibility, 30-second boundary, stale/reboot/gap handling,
  replay isolation, RPC correlation and timeouts.
- 5 backend tests passed: strict boolean validation, actual ACK false, transport/device
  errors, timeout and snapshots.
- 16 export/JavaScript/source tests passed, including regenerated artifact identity,
  executing both schema alarm scripts, no false FAN inference, Mute awaiting ACK,
  model source integrity, nine CSV hashes and identical board wire protocols.
- Total: 71 automated Python/JavaScript tests passed, with no skips in the final run.
- Firmware C host harness compiled with warnings-as-errors and passed actual RPC parser,
  ACK, mute/GPIO failure, invalid/stale buzzer and B absence-history checks. GPIO/RTOS/USB
  are host stubs; cJSON is the original dependency supplied in the archive.
- Actual detector + C bridge compiled with warnings-as-errors. Synthetic smoke cases
  passed labels, high power, 3 transitions, warmup, clearing and invalidation.
- The supplied legacy fan CSV passed 1,200 rows / 1,144 ready windows for mean and alarm.
  That CSV has old score_w columns and no v2 label oracle. It is not the 2,522-row v2
  replay claimed in the archive README. No full v2 golden-validation claim is made.
- Python compileall passed. The supplied v2 log was replayed through serial_publisher;
  it retained the model fields and was correctly labelled REPLAY_LOG.

## Still requires ESP-IDF, physical boards and the actual CoreIOT tenant

1. Full firmware build/flash with the matching ESP-IDF environment for ESP32-S3 and
   ESP32-C3; SDK/component dependency resolution, actual RAM/stack use and USB behavior.
2. Confirm both STA MAC addresses, channel 6, radar UART/OUT health, stationary-person
   detection and lux. Test B reboot/disconnect and presence at the 29/30-second boundary.
3. Verify active-low GPIO 8 on this board, physical buzzer mute/unmute, stale shutdown
   and device reboot. ACK confirms software/GPIO state, not measured sound.
4. Test Dashboard -> cloud MQTT -> local MQTT -> USB -> actual Node A -> ACK end to end.
   No live cloud tenant, physical USB/ESP-NOW or hardware inference result was asserted.
5. Import/update the widget bundle, Dashboard and Rule Chain on CoreIOT, map SEG Node A
   to SMART_ENERGY_DEMO (or the chosen token's device), preserve Root RPC routing and
   disable the old HIGH_POWER/OVER_POWER 1000 W branch. Existing server configuration
   does not change when local JSON files change.
6. Browser layout/responsive rendering and server-version/FQN compatibility remain
   unverified. Scripts were executed in QuickJS; no browser screenshot was claimed.

Fan-waste is a Gateway/cloud alarm and does not currently drive the board's buzzer.
Offline telemetry durability, persistent RPC cache and physical sound feedback are
not implemented. See [schema 2 migration](SCHEMA2_MIGRATION.md) and [runbook](../README.md).
