"""MQTT callbacks enqueue; only the serial owner writes the USB port."""
import json
import time
from queue import Queue, Empty, Full


class SerialRPC:
    def __init__(self, ack, clock=time.monotonic):
        self.commands = Queue(maxsize=128)
        self.ack, self.clock = ack, clock

    def enqueue(self, payload, retained=False):
        if retained:
            return
        try:
            command = json.loads(payload)
            if not isinstance(command, dict):
                return
            request_id = command.get('request_id')
            if not isinstance(request_id, str) or not 1 <= len(request_id) <= 96:
                return
            method = command.get('method')
            if method not in ('getStateMUTE', 'setStateMUTE'):
                self.error(request_id, 'unsupported method')
                return
            if method == 'setStateMUTE' and type(command.get('params')) is not bool:
                self.error(request_id, 'params must be boolean')
                return
            wire = ('SEG_CMD,' + json.dumps(command, separators=(',', ':'), ensure_ascii=True) + '\n').encode()
            if len(wire) > 511:
                self.error(request_id, 'command too long')
                return
            try:
                self.commands.put_nowait((self.clock(), request_id, wire))
            except Full:
                self.error(request_id, 'serial command queue full')
        except (ValueError, UnicodeError):
            return

    def error(self, request_id, message):
        self.ack({'request_id': request_id, 'result': {'error': message}})

    def drain(self, stream):
        for _ in range(8):
            try:
                queued_at, request_id, wire = self.commands.get_nowait()
            except Empty:
                return
            if self.clock() - queued_at > 2:
                self.error(request_id, 'serial command expired before write')
                continue
            try:
                if stream.write(wire) != len(wire):
                    self.error(request_id, 'partial serial write; state unknown')
            except (OSError, TimeoutError) as exc:
                self.error(request_id, 'serial write failed; state unknown')
                raise OSError('serial command write failed') from exc

    def receive(self, line):
        if not line.startswith('SEG_ACK,'):
            return False
        try:
            data = json.loads(line[len('SEG_ACK,'):])
            if not isinstance(data, dict) or not isinstance(data.get('request_id'), str):
                return True
            result = data.get('result')
            if type(result) is bool or (isinstance(result, dict) and isinstance(result.get('error'), str)):
                self.ack(data)
        except (ValueError, UnicodeError):
            pass
        return True
