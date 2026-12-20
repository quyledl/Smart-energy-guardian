"""Nhan RPC tu CoreIOT, gui xuong ESP32 va cho ACK."""
import json
import os
import time
from getpass import getpass
from queue import Queue, Empty

import paho.mqtt.client as mqtt
import rpc_bridge
from energy_alerts import EnergyAlerts
from config import (
    LOCAL_HOST, LOCAL_PORT, CLOUD_HOST, CLOUD_PORT,
    LOCAL_TELEMETRY, LOCAL_COMMAND, LOCAL_ACK, LOCAL_STATE,
    CLOUD_TELEMETRY, CLOUD_RPC_REQUEST, CLOUD_RPC_RESPONSE,
)

# MQTT chay o luong rieng. Dua ban tin vao hang doi de vong lap chinh xu ly.
# Nhu vay khong can dung lock trong phan RPC.
events = Queue()
alerts = EnergyAlerts()
local_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='seg_gateway_local')
cloud_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='seg_gateway_cloud')


def send_command(command):
    message = local_client.publish(LOCAL_COMMAND, json.dumps(command), qos=1, retain=False)
    print('[RPC] Gui local:', command['method'], 'request_id=', command['request_id'],
          'publish_rc=', message.rc, flush=True)
    return message.rc == mqtt.MQTT_ERR_SUCCESS


def send_response(request_id, result):
    print('[RPC] Tra CoreIOT:', request_id, result, flush=True)
    topic = CLOUD_RPC_RESPONSE + request_id
    message = cloud_client.publish(topic, json.dumps(result), qos=1, retain=False)
    if message.rc != mqtt.MQTT_ERR_SUCCESS:
        print('[RPC] Chua gui duoc phan hoi, ma loi:', message.rc)


def on_local_connect(client, userdata, flags, reason_code, properties):
    print('[LOCAL] Ket noi:', reason_code)
    if reason_code == 0:
        client.subscribe([(LOCAL_TELEMETRY, 1), (LOCAL_ACK, 1)])


def on_cloud_connect(client, userdata, flags, reason_code, properties):
    print('[CLOUD] Ket noi:', reason_code)
    if reason_code == 0:
        client.subscribe(CLOUD_RPC_REQUEST, qos=1)


def on_local_disconnect(client, userdata, flags, reason_code, properties):
    events.put(('disconnect', None))


def publish_state(data):
    if data is None:
        return
    try:
        payload = json.dumps(data, allow_nan=False)
    except (ValueError, TypeError):
        print('[MQTT] Non-finite or invalid telemetry ignored')
        return
    local_client.publish(LOCAL_STATE, payload, qos=1, retain=False)
    if cloud_client.is_connected():
        cloud_client.publish(CLOUD_TELEMETRY, payload, qos=1, retain=False)


def on_cloud_message(client, userdata, message):
    events.put(('cloud', message))


def on_local_message(client, userdata, message):
    events.put(('local', message))


def handle_message(source, message):
    if source == 'disconnect':
        print('[LOCAL] Mat ket noi')
        rpc_bridge.disconnected()
        publish_state(alerts.invalidate())
        return

    # Khong thuc hien lai lenh dieu khien da duoc broker luu tu truoc.
    if message.retain:
        return
    try:
        data = json.loads(message.payload)
    except (ValueError, UnicodeError):
        print('[MQTT] JSON khong hop le')
        if source == 'cloud':
            request_id = message.topic.split('/')[-1]
            send_response(request_id, {'error': 'invalid JSON'})
        return

    if source == 'cloud':
        request_id = message.topic.split('/')[-1]
        print('[RPC] Nhan tu CoreIOT:', request_id, data, flush=True)
        rpc_bridge.request(request_id, data, local_client.is_connected())
    elif message.topic == LOCAL_ACK:
        accepted = rpc_bridge.acknowledge(data)
        if not accepted:
            print('[RPC] Bo qua ACK sai, trung hoac den muon')
    elif message.topic == LOCAL_TELEMETRY:
        if isinstance(data, dict) and 'schema_version' in data:
            try:
                data = alerts.update(data)
            except ValueError as exc:
                print('[MQTT] Node A telemetry khong hop le:', exc)
                return
            publish_state(data)
        elif isinstance(data, dict) and 'power_w' in data:
            data.update(load_class='UNKNOWN', classification_valid=False,
                        transition_count='UNKNOWN', mean_power_w='UNKNOWN',
                        high_power_limit_w='UNKNOWN', ai_status='NO_MODEL', alarm='UNKNOWN',
                        buzzer_active='UNKNOWN',
                        decision_valid=False, fan_waste_state='UNKNOWN',
                        node_a_status='ONLINE', valid=False,
                        presence_valid=False, lux_valid=False,
                        abnormal_consumption_state='UNKNOWN', presence='UNKNOWN',
                        lux='UNKNOWN', node_b_status='WAITING', source='SIM_LEGACY',
                        gateway_rx_ts_ms=time.time_ns() // 1_000_000)
            publish_state(data)


def main():
    token = os.getenv('SEG_COREIOT_TOKEN')
    if not token:
        token = getpass('CoreIOT Access Token: ').strip()
    if not token:
        raise SystemExit('Can nhap token CoreIOT')

    timeout = float(os.getenv('SEG_RPC_TIMEOUT', '10'))
    if not 0 < timeout <= 300:
        raise SystemExit('SEG_RPC_TIMEOUT phai lon hon 0 va khong qua 300 giay')
    rpc_bridge.setup(send_command, send_response, timeout)
    cloud_client.username_pw_set(token)
    local_client.on_connect = on_local_connect
    local_client.on_disconnect = on_local_disconnect
    local_client.on_message = on_local_message
    cloud_client.on_connect = on_cloud_connect
    cloud_client.on_message = on_cloud_message

    try:
        for client in (local_client, cloud_client):
            client.reconnect_delay_set(min_delay=1, max_delay=30)
        local_client.connect_async(LOCAL_HOST, LOCAL_PORT, 60)
        cloud_client.connect_async(CLOUD_HOST, CLOUD_PORT, 60)
        local_client.loop_start()
        cloud_client.loop_start()
        print('Gateway dang chay. Nhan Ctrl+C de dung.')

        while True:
            try:
                source, message = events.get(timeout=0.1)
                handle_message(source, message)
            except Empty:
                pass
            rpc_bridge.expire()
            publish_state(alerts.expire())
    except KeyboardInterrupt:
        print('Dang dung gateway...')
    finally:
        rpc_bridge.disconnected()
        for client in (local_client, cloud_client):
            client.disconnect()
            client.loop_stop()


if __name__ == '__main__':
    main()
