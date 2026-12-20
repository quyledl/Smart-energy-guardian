"""Bridge Node A USB JSON lines to the existing local MQTT gateway."""
import argparse
import json
import sys
import time
from queue import Empty
from threading import Lock

from node_a_telemetry import parse_line, stale
from serial_rpc import SerialRPC


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--port', help='USB serial port, e.g. COM5')
    source.add_argument('--log', help='Replay a UTF-8 serial capture')
    parser.add_argument('--baud', type=int, default=115200)
    parser.add_argument('--stale-seconds', type=float, default=6)
    parser.add_argument('--stdout', action='store_true', help='Validate and print JSON without MQTT')
    args = parser.parse_args()
    if not 0 < args.stale_seconds < float('inf'):
        parser.error('--stale-seconds must be positive and finite')

    client = None
    stream = None
    last = None
    last_at = time.monotonic()
    marked_stale = False
    buffer = ''
    dropping = False
    rpc = None
    rpc_ready = False
    rpc_lock = Lock()
    last_byte_at = time.monotonic()

    def set_rpc_ready(ready):
        nonlocal rpc_ready
        with rpc_lock:
            rpc_ready = ready
            if not ready and rpc is not None:
                # Never carry commands from the old USB session into a new one.
                while True:
                    try:
                        _, request_id, _ = rpc.commands.get_nowait()
                    except Empty:
                        break
                    rpc.error(request_id, 'serial disconnected; state unknown')

    def mark_stale():
        nonlocal marked_stale
        if last is not None and not marked_stale:
            publish(stale(last))
            marked_stale = True

    def disconnect_serial(exc):
        nonlocal stream, buffer, dropping
        set_rpc_ready(False)
        old, stream = stream, None
        if old is not None:
            try:
                old.close()
            except OSError:
                pass
        buffer, dropping = '', False
        mark_stale()
        print(f'[SERIAL] Disconnected {args.port}: {exc}; retry in 2s', file=sys.stderr, flush=True)

    def publish(data):
        payload = json.dumps(data, allow_nan=False)
        if args.stdout:
            print(payload, flush=True)
        else:
            import paho.mqtt.client as mqtt
            info = client.publish(topic, payload, qos=1, retain=False)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                print('[SERIAL] MQTT publish failed:', info.rc, file=sys.stderr)

    try:
        if args.port:
            import serial
        else:
            stream = open(args.log, encoding='utf-8')
        if not args.stdout:
            import paho.mqtt.client as mqtt
            from config import LOCAL_HOST, LOCAL_PORT, LOCAL_TELEMETRY, LOCAL_COMMAND, LOCAL_ACK
            topic = LOCAL_TELEMETRY
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='seg_node_a_usb')
            if args.port:
                rpc = SerialRPC(lambda data: client.publish(LOCAL_ACK, json.dumps(data), qos=1, retain=False))

                def on_connect(client, userdata, flags, reason_code, properties):
                    if reason_code == 0:
                        client.subscribe(LOCAL_COMMAND, qos=1)

                def on_message(client, userdata, message):
                    with rpc_lock:
                        if rpc_ready:
                            rpc.enqueue(message.payload, message.retain)
                        elif not message.retain:
                            try:
                                command = json.loads(message.payload)
                                request_id = command.get('request_id') if isinstance(command, dict) else None
                                if isinstance(request_id, str) and 1 <= len(request_id) <= 96:
                                    rpc.error(request_id, 'serial offline or awaiting telemetry; state unknown')
                            except (ValueError, UnicodeError):
                                pass

                client.on_connect, client.on_message = on_connect, on_message
            client.reconnect_delay_set(min_delay=1, max_delay=30)
            client.connect(LOCAL_HOST, LOCAL_PORT, 60)
            client.loop_start()
        while True:
            if args.port and stream is None:
                try:
                    stream = serial.Serial(args.port, args.baud, timeout=0.1, write_timeout=1)
                    buffer, dropping = '', False
                    last_byte_at = time.monotonic()
                    print(f'[SERIAL] Connected {args.port}; waiting for telemetry', file=sys.stderr, flush=True)
                except OSError as exc:
                    disconnect_serial(exc)
                    time.sleep(2)
                    continue
            try:
                if rpc is not None and rpc_ready:
                    rpc.drain(stream)
                line = stream.readline()
                if args.port:
                    if line:
                        last_byte_at = time.monotonic()
                    elif time.monotonic() - last_byte_at > max(10, args.stale_seconds):
                        raise OSError('no serial bytes received')
            except OSError as exc:
                if not args.port:
                    raise
                disconnect_serial(exc)
                time.sleep(2)
                continue
            if not line and args.log:
                break
            if isinstance(line, bytes):
                # Invalid/partial records are discarded; they never refresh validity.
                line = line.decode('utf-8', errors='replace')
            buffer += line
            if len(buffer) > 16384:
                buffer, dropping = '', True
            complete = buffer.endswith('\n')
            if dropping:
                if line.endswith('\n'):
                    dropping = False
                buffer = ''
                complete = False
            record = buffer.strip() if complete else ''
            if complete:
                buffer = ''
            if rpc is not None and rpc.receive(record):
                record = ''
            try:
                data = parse_line(record)
            except (ValueError, TypeError) as exc:
                print('[SERIAL] Ignored invalid telemetry:', exc, file=sys.stderr)
                data = None
            if data is not None:
                if args.log:
                    data['recorded_source'] = data['source']
                    data['source'] = 'REPLAY_LOG'
                data['node_a_status'] = 'ONLINE'
                # Receipt timestamp is NOT the board's uptime or sample timestamp.
                data['gateway_rx_ts_ms'] = time.time_ns() // 1_000_000
                publish(data)
                last, last_at, marked_stale = data, time.monotonic(), False
                if args.port and not rpc_ready:
                    set_rpc_ready(True)
                    print('[SERIAL] Telemetry restored; RPC ready', file=sys.stderr, flush=True)
            elif last is not None and not marked_stale and time.monotonic() - last_at > args.stale_seconds:
                set_rpc_ready(False)
                mark_stale()
    except KeyboardInterrupt:
        pass
    finally:
        set_rpc_ready(False)
        if not args.log:
            mark_stale()
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass
        if client is not None:
            client.disconnect()
            client.loop_stop()


if __name__ == '__main__':
    main()
