"""Xu ly RPC bang cac ham don gian. Chi goi tu vong lap chinh cua gateway."""
import json
import time
import uuid

# Cac lenh dang cho ESP32 tra loi va cac ket qua vua hoan thanh.
pending = {}
completed = {}
clock = time.monotonic
send_command = None
send_response = None
timeout_seconds = 10


def setup(command_function, response_function, timeout=10, time_function=time.monotonic):
    global send_command, send_response, timeout_seconds, clock
    send_command = command_function
    send_response = response_function
    timeout_seconds = timeout
    clock = time_function
    pending.clear()
    completed.clear()


def finish(local_id, result):
    # Doi ID noi bo ve dung ID ma CoreIOT da gui.
    request_info = pending.pop(local_id)
    cloud_id = request_info['cloud_id']
    completed[cloud_id] = {
        'expires_at': clock() + 120,
        'request': request_info['request'],
        'result': result,
    }
    if len(completed) > 256:
        oldest_id = next(iter(completed))
        del completed[oldest_id]
    send_response(cloud_id, result)


def request(cloud_id, data, connected):
    expire()
    if not isinstance(data, dict):
        send_response(cloud_id, {'error': 'request must be an object'})
        return

    method = data.get('method')
    params = data.get('params')
    if method not in ('getStateMUTE', 'setStateMUTE'):
        send_response(cloud_id, {'error': 'unsupported method'})
        return
    if method == 'setStateMUTE' and type(params) is not bool:
        send_response(cloud_id, {'error': 'params must be boolean'})
        return

    # MQTT co the gui lai mot lenh. Tra ket qua cu neu lenh da xong.
    request_text = json.dumps([method, params], sort_keys=True)
    previous = completed.get(cloud_id)
    if previous is not None and previous['request'] == request_text:
        send_response(cloud_id, previous['result'])
        return
    for request_info in pending.values():
        if request_info['cloud_id'] == cloud_id:
            return

    if not connected:
        send_response(cloud_id, {'error': 'local broker disconnected'})
        return
    if len(pending) >= 128:
        send_response(cloud_id, {'error': 'gateway busy'})
        return

    # ID rieng giup khong nham ACK voi nguon dieu khien khac.
    local_id = 'cloud-' + uuid.uuid4().hex
    pending[local_id] = {
        'cloud_id': cloud_id,
        'deadline': clock() + timeout_seconds,
        'request': request_text,
    }
    command = {'request_id': local_id, 'method': method, 'params': params}
    sent = send_command(command)
    if not sent:
        finish(local_id, {'error': 'command publish failed'})


def acknowledge(data):
    expire()
    if not isinstance(data, dict):
        return False
    local_id = data.get('request_id')
    if not isinstance(local_id, str) or local_id not in pending:
        return False

    result = data.get('result')
    if type(result) is not bool:
        if not isinstance(result, dict):
            return False
        if not isinstance(result.get('error'), str):
            return False
    finish(local_id, result)
    return True


def expire():
    now = clock()
    # Dung list() vi se xoa phan tu trong luc duyet dictionary.
    for cloud_id, reply in list(completed.items()):
        if reply['expires_at'] <= now:
            del completed[cloud_id]
    for local_id, request_info in list(pending.items()):
        if request_info['deadline'] <= now:
            finish(local_id, {'error': 'device ACK timeout; state unknown'})


def disconnected():
    for local_id in list(pending):
        finish(local_id, {'error': 'local broker disconnected; state unknown'})
