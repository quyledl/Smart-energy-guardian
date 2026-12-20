"""PC dashboard and two-way mute RPC over the existing local MQTT broker.

Run from this directory: python -m uvicorn app:app --host 127.0.0.1 --port 8000
This PC server alone does NOT satisfy T07 (HTTP server on ESP32).
"""
import json
import os
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import paho.mqtt.client as mqtt
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, StrictBool
from typing import Literal

LOCK = threading.Lock()
latest = {}
pending = {}
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="seg_backend_ui")
LOCAL_HOST = os.getenv("SEG_LOCAL_HOST", "127.0.0.1")
LOCAL_PORT = int(os.getenv("SEG_LOCAL_PORT", "1883"))


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print("[WEB] MQTT local connected")
        client.subscribe([("seg/state", 1), ("seg/ack", 1)])
    else:
        print("[WEB] MQTT connection error:", reason_code)


def on_message(client, userdata, msg):
    if msg.retain:
        return
    try:
        payload = json.loads(msg.payload)
        if isinstance(payload, dict):
            with LOCK:
                if msg.topic == 'seg/state':
                    latest.clear()
                    latest.update(payload)
                elif msg.topic == 'seg/ack':
                    request_id = payload.get('request_id')
                    result = payload.get('result')
                    if (isinstance(request_id, str) and request_id in pending and
                        (type(result) is bool or isinstance(result, dict) and isinstance(result.get('error'), str))):
                        call = pending[request_id]
                        if not call['event'].is_set():
                            call['result'] = result
                            call['event'].set()
    except (ValueError, TypeError):
        print("[WEB] Invalid telemetry JSON")


client.on_connect = on_connect
client.on_message = on_message


def on_disconnect(client, userdata, flags, reason_code, properties):
    with LOCK:
        for call in pending.values():
            call['result'] = {'error': 'local broker disconnected; state unknown'}
            call['event'].set()


client.on_disconnect = on_disconnect


@asynccontextmanager
async def lifespan(app: FastAPI):
    client.connect(LOCAL_HOST, LOCAL_PORT, 60)
    client.loop_start()
    yield
    client.disconnect()
    client.loop_stop()


app = FastAPI(title="Smart Energy Guardian - Local Dashboard", lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"service": "seg-local-web", "mqtt_connected": client.is_connected()}


@app.get("/api/energy")
def energy():
    with LOCK:
        return dict(latest)


class RPCRequest(BaseModel):
    method: Literal['getStateMUTE', 'setStateMUTE']
    params: StrictBool | None = None


@app.post('/api/rpc')
def rpc(request: RPCRequest):
    if request.method == 'setStateMUTE' and type(request.params) is not bool:
        raise HTTPException(422, 'params must be boolean')
    if not client.is_connected():
        raise HTTPException(503, 'local broker disconnected')
    request_id = 'web-' + uuid.uuid4().hex
    call = {'event': threading.Event(), 'result': None}
    with LOCK:
        if len(pending) >= 128:
            raise HTTPException(503, 'RPC busy')
        pending[request_id] = call
    try:
        message = client.publish('seg/cmd', json.dumps({
            'request_id': request_id, 'method': request.method, 'params': request.params
        }), qos=1, retain=False)
        if message.rc != mqtt.MQTT_ERR_SUCCESS:
            raise HTTPException(503, 'command publish failed')
        if not call['event'].wait(10):
            raise HTTPException(504, 'device ACK timeout; state unknown')
        result = call['result']
        if isinstance(result, dict):
            raise HTTPException(502, result['error'])
        return {'request_id': request_id, 'result': result}
    finally:
        with LOCK:
            pending.pop(request_id, None)
