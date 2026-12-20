"""Derived alarm states; one ordered Node A stream per gateway, no AI inference."""
import time

from node_a_telemetry import normalize, stale

STALE_SECONDS = 6
ABSENCE_SECONDS = 30


class EnergyAlerts:
    def __init__(self, clock=time.monotonic, wall_clock=time.time):
        self.clock, self.wall_clock = clock, wall_clock
        self.last = None
        self.last_at = None
        self.absent_at = None
        self.absent_uptime = None
        self.invalidated = False

    def reset_absence(self):
        self.absent_at = self.absent_uptime = None

    def update(self, payload):
        now = self.clock()
        data = normalize(payload)
        # Preserve USB receipt age across MQTT buffering/reconnect. Re-stamping
        # a queued sample here would make historical AI decisions look current.
        stamp = data.get('gateway_rx_ts_ms')
        if stamp is not None:
            age_ms = self.wall_clock() * 1000 - stamp if type(stamp) is int else float('inf')
            if not -1000 <= age_ms <= STALE_SECONDS * 1000:
                data = stale(data)
        old = self.last
        if old and data['uptime_ms'] == old['uptime_ms'] and data['sequence'] == old['sequence']:
            if data.get('node_a_status') != 'STALE':
                return None
        continuous = False
        if old and self.last_at is not None and not self.invalidated:
            continuous = (0 <= now - self.last_at <= STALE_SECONDS
                          and (data['sequence'] - old['sequence']) % (2**32) == 1
                          and 1500 <= data['uptime_ms'] - old['uptime_ms'] <= 2500
                          and data.get('node_b_boot_id') == old.get('node_b_boot_id')
                          and all(data[k] == old[k] for k in ('schema_version', 'model', 'model_scope', 'channel_id')))
        if not continuous:
            self.reset_absence()
        online = data.get('node_a_status', 'ONLINE') == 'ONLINE'
        real = online and data['valid'] and data['source'] == 'PZEM_REAL'
        data['node_a_status'] = 'ONLINE' if online else 'STALE'
        data['gateway_rx_ts_ms'] = data.get('gateway_rx_ts_ms', int(self.wall_clock() * 1000)) if online else (old or data).get('gateway_rx_ts_ms', 0)
        data['abnormal_consumption_state'] = (
            ('ACTIVE' if data['alarm'] == 1 else 'CLEAR')
            if real and data['decision_valid'] else 'UNKNOWN')
        sensors_known = real and data['node_b_status'] == 'ONLINE' and data['presence_valid']
        data['fan_absence_seconds'] = 0
        data['fan_waste_state'] = 'UNKNOWN'
        if not sensors_known:
            self.reset_absence()
        elif data['presence'] is True:
            self.reset_absence()
            data['fan_waste_state'] = 'CLEAR'
        elif not data['classification_valid']:
            self.reset_absence()
        elif data['load_class'] not in ('FAN', 'fan'):
            self.reset_absence()
            data['fan_waste_state'] = 'CLEAR'
        else:
            if type(data['node_b_absence_ms']) not in (int, float):
                self.reset_absence()
                self.last, self.last_at, self.invalidated = data, now, not online
                return data
            if self.absent_at is None:
                self.absent_at, self.absent_uptime = now, data['uptime_ms']
            elapsed = min(now - self.absent_at, (data['uptime_ms'] - self.absent_uptime) / 1000,
                          data['node_b_absence_ms'] / 1000)
            data['fan_absence_seconds'] = max(0, elapsed)
            data['fan_waste_state'] = 'ACTIVE' if elapsed >= ABSENCE_SECONDS else 'CLEAR'
        self.last, self.last_at, self.invalidated = data, now, not online
        return data

    def invalidate(self):
        self.reset_absence()
        if self.last is None or self.invalidated:
            return None
        self.invalidated = True
        self.last = stale(self.last)
        return dict(self.last)

    def expire(self):
        if self.last_at is not None and self.clock() - self.last_at > STALE_SECONDS:
            return self.invalidate()
        return None
