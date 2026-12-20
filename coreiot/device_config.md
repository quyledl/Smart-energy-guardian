# CoreIOT device configuration

See [run and import instructions](../README.md#dashboard-và-rule-chain-json) and [MQTT/RPC contract](mqtt_contract.md).

Use one Node A device token, one Gateway instance, and map dashboard alias `SEG Node A` to that same device. Do not use a ThingsBoard Gateway device/API for this architecture. Node B telemetry is relayed by Node A.

The generated alias now defaults to `SMART_ENERGY_DEMO`, matching the existing
CoreIOT device shown by the user. Firmware/telemetry is schema 2 with
fan-adapter-v2. See [schema 2 migration and import checklist](SCHEMA2_MIGRATION.md).
