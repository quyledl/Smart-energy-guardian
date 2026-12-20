# Gateway Smart Energy Guardian

Supports Node A schema 1 and schema 2 (fan-adapter-v2 / fan_adapter).
See [the runbook](../../README.md), [schema 2 migration](../../coreiot/SCHEMA2_MIGRATION.md)
and [MQTT/RPC contract](../../coreiot/mqtt_contract.md).

Flow: Node B -> ESP-NOW -> Node A -> USB SEG_JSON -> serial_publisher.py ->
seg/telemetry -> gateway.py -> CoreIOT and seg/state -> local Dashboard.
RPC: cloud/web -> seg/cmd -> SEG_CMD -> Node A -> SEG_ACK -> seg/ack -> response.
Only a correlated device boolean ACK confirms mute. One owner per USB port.

node_a_telemetry.py validates both contracts. V2 preserves lower-case model labels,
0-7 window transition count, mean/limit/alarm and buzzer_active. It derives identity
validity for fan/adapter/no_load; high_power and unnormal never imply FAN.
score_w/threshold_w stay UNKNOWN in v2. V1 old firmware remains supported.
energy_alerts.py requires fresh real data and 30 seconds of continuous absence,
including node_b_absence_ms from the integrated Node A. The original v2 archive
without absence extension is accepted but cannot activate the waste alarm.

Do not run mock and real serial bridge together. Log replay uses REPLAY_LOG and
cannot open production alarms. See root README for all test commands.
