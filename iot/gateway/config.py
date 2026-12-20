"""Shared MQTT contract for the TV3 Smart Energy Guardian demo."""
import os

LOCAL_HOST = os.getenv("SEG_LOCAL_HOST", "127.0.0.1")
LOCAL_PORT = int(os.getenv("SEG_LOCAL_PORT", "1883"))
CLOUD_HOST = os.getenv("SEG_CLOUD_HOST", "app.coreiot.io")
CLOUD_PORT = int(os.getenv("SEG_CLOUD_PORT", "1883"))

LOCAL_TELEMETRY = "seg/telemetry"
LOCAL_COMMAND = "seg/cmd"
LOCAL_ACK = "seg/ack"
LOCAL_STATE = "seg/state"

CLOUD_TELEMETRY = "v1/devices/me/telemetry"
CLOUD_RPC_REQUEST = "v1/devices/me/rpc/request/+"
CLOUD_RPC_RESPONSE = "v1/devices/me/rpc/response/"
CLOUD_ATTRIBUTES = "v1/devices/me/attributes"
