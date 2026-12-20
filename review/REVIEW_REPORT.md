# Smart Energy Guardian - source review

This review checks the current workspace without changing application source,
connecting to the real CoreIOT tenant, opening a board serial port or flashing a board.
The source hashes before/after the review are identical. Existing export tests
regenerated Dashboard/Rule Chain/HTML byte-identically.

## Result

- Automated unit tests: 71, skipped: 0, all commands passed: True.
- Gateway/backend/export/JavaScript test logs are under review/test_logs.
- Existing firmware host checks cover actual C RPC/ACK and buzzer logic with
  GPIO/USB/RTOS stubs; actual C++ model and bridge smoke checks; legacy fan replay.
- Python syntax and JSON parse checks passed for the selected source files.

## Cross-component findings

- Node A exports schema_version=2, model=fan-adapter-v2, scope=fan_adapter.
  Gateway validates that contract and retains schema-1 compatibility.
- Load labels, 0-7 window transition count, mean power, model limit, alarm,
  buzzer_muted/buzzer_active and sensor-validity flags are consistent.
  V2 does not fabricate score_w or threshold_w; they overwrite old values with UNKNOWN.
- high_power/unnormal do not identify FAN. The supplied high-power/present packet
  routes to abnormal ACTIVE and waste CLEAR in unit tests.
- Node A receiver and Node B sender use identical 44-byte ESP-NOW protocol headers,
  channel 6 and 2-second sampling; configured peer MACs require real-board verification.
- Fan-waste requires an explicit fan result plus valid continuous absence for 30 s.
  Node A evidence, board uptime and gateway monotonic duration gate activation.
  Invalid/stale/reboot/gap resets proof; UNKNOWN does not clear an open cloud alarm.
- Serial frame prefixes SEG_JSON / SEG_CMD / SEG_ACK, boolean mute params,
  request IDs and ACK correlation match across firmware, bridge and cloud gateway.
- Cloud device MQTT topics match the ThingsBoard device API. Dashboard uses the
  two-way control API with 15 s timeout; Gateway defaults to a 10 s ACK deadline.
- Dashboard has 45 telemetry keys. Alias defaults to SMART_ENERGY_DEMO.
  The non-root Rule Chain creates ABNORMAL_CONSUMPTION and FAN_ENERGY_WASTE;
  no fixed 1000 W threshold branch is present. Existing server rules need a manual import/update.

## Review limitations and follow-up

1. Full ESP-IDF builds, actual USB/ESP-NOW/radar/lux/buzzer, device resource use and
   cloud-to-board round trips remain unverified. No board was flashed.
2. CoreIOT was checked against local exports/contracts and public ThingsBoard APIs,
   not an authenticated live tenant. Import permissions, widget FQN/server-version
   compatibility, Root telemetry/RPC links and alias selection need tenant verification.
3. The supplied golden CSV is legacy fan data: 1,200 rows / 1,144 ready windows.
   It has no complete v2 label oracle. Do not treat the host replay as full v2 accuracy validation.
4. tools/check_firmware_host.py requires the original Node A ZIP for its cJSON
   test dependency. That original ZIP is intentionally not nested in this source package.
   Supply --node-a-zip PATH when running optional host checks on another computer.
5. Firmware Node B hardware drivers and full firmware startup are not executed by
   the Python unit tests. The test support headers are host-only, not ESP-IDF replacements.
6. Fan-waste is a Gateway/cloud alarm; the Node A buzzer currently follows its local
   abnormal-consumption model. Offline delivery/RPC-cache durability are not implemented.

## Package contents and exclusions

Includes current Gateway, backend, Node A/B source/configs, model/datasets, tests,
Dashboard/widget JSON, Rule Chain JSON, documentation and review evidence.
Excludes .venv, backups, build/.build, managed_components, bytecode, compiled binaries,
Git/IDE/private directories, credential-named files and original nested ZIP archives.
No credential values were found by the literal/provider-token/private-key pattern scan.
A second scan is performed on every archived text entry before finalizing this ZIP.
Public endpoints, environment variable names, hashes and device MAC addresses remain.
See review/source_manifest.json for SHA-256 hashes of all archived files.

## Reproduce unit tests after extraction

Create a fresh local Python environment; the existing .venv was excluded:

    py -3 -m venv .venv
    .venv\Scripts\python.exe -m pip install -r iot/gateway/requirements.txt -r test/requirements.txt
    .venv\Scripts\python.exe -B -m unittest discover -s iot/gateway -p "test_*.py" -v
    .venv\Scripts\python.exe -B -m unittest discover -s iot/backend -p "test_*.py" -v
    .venv\Scripts\python.exe -B -m unittest discover -s test -p "test_*.py" -v

Optional firmware host checks also need gcc/g++ and the original Node A ZIP:

    .venv\Scripts\python.exe tools/check_firmware_host.py --node-a-zip PATH_TO_ORIGINAL_NODE_A_ZIP

Do not run main/test_buzzer_rpc.py as a unit test: it is a manual serial tool that
opens a physical port. No manual board tools were run during this review.

## API references

- https://thingsboard.io/docs/reference/mqtt-api/
- https://thingsboard.io/docs/user-guide/contribution/widgets-development/rpc-control/
- CoreIOT import/setup checklist: coreiot/SCHEMA2_MIGRATION.md.
