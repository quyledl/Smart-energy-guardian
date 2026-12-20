"""Simulate TV1 ESP32 over local Mosquitto: 2-channel telemetry and RPC ACK."""
import json
import math
import time

import paho.mqtt.client as mqtt
from config import LOCAL_HOST, LOCAL_PORT, LOCAL_TELEMETRY, LOCAL_COMMAND, LOCAL_ACK

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="seg_mock_esp32")
state = {"mute": False}


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print("[MOCK] Connected to local MQTT")
        client.subscribe(LOCAL_COMMAND, qos=1)
    else:
        print("[MOCK] Failed:", reason_code)


def on_message(client, userdata, msg):
    if msg.retain:
        return
    try:
        cmd = json.loads(msg.payload)
        if not isinstance(cmd, dict):
            return
        request_id = cmd["request_id"]
        if not isinstance(request_id, str) or not request_id:
            return
        method = cmd["method"]
        if method == "getStateMUTE":
            result = state["mute"]
        elif method == "setStateMUTE" and type(cmd.get("params")) is bool:
            state["mute"] = cmd["params"]
            result = state["mute"]
        else:
            result = {"error": "unknown command or invalid parameters"}
        client.publish(LOCAL_ACK,
                       json.dumps({"request_id": request_id, "result": result}), qos=1)
        print("[MOCK] RPC:", method, "->", result)
    except (ValueError, KeyError, TypeError) as exc:
        print("[MOCK] Bad command:", exc)


client.on_connect = on_connect
client.on_message = on_message
client.connect(LOCAL_HOST, LOCAL_PORT, 60)
client.loop_start()

step = 0
energy1 = 1.25
energy2 = 0.85
try:
    while True:
        v1 = 220.0 + 1.5 * math.sin(step / 5)
        v2 = 219.0 + 1.2 * math.cos(step / 6)
        c1 = 2.1 + 0.2 * math.sin(step / 4)
        c2 = 1.2 + 0.1 * math.cos(step / 4)
        p1 = v1 * c1 * 0.9
        p2 = v2 * c2 * 0.9
        energy1 += p1 * 3 / 3_600_000
        energy2 += p2 * 3 / 3_600_000
        payload = {
            "sample_ts_ms": int(time.time() * 1000),
            "ch1_voltage_v": round(v1, 2), "ch1_current_a": round(c1, 3),
            "ch1_power_w": round(p1, 2), "ch1_energy_kwh": round(energy1, 4),
            "ch2_voltage_v": round(v2, 2), "ch2_current_a": round(c2, 3),
            "ch2_power_w": round(p2, 2), "ch2_energy_kwh": round(energy2, 4),
            "power_w": round(p1 + p2, 2),
            "source": "SIM_LEGACY",
            "ai_status": "NO_MODEL",
            "load_class": "UNKNOWN", "alarm": "UNKNOWN",
            "buzzer_muted": state["mute"],
        }
        client.publish(LOCAL_TELEMETRY, json.dumps(payload), qos=1)
        print("[MOCK] Sent: power_w=", payload["power_w"],
              " muted=", state["mute"])
        step += 1
        time.sleep(3)
except KeyboardInterrupt:
    print("Stopping mock ESP32")
finally:
    client.disconnect()
    client.loop_stop()
