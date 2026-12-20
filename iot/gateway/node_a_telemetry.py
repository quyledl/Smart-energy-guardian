"""Node A wire schema. UNKNOWN is explicit so latest values cannot look normal."""
import json
import math

MEASUREMENTS = ('voltage_v', 'current_a', 'power_w', 'energy_kwh',
                'frequency_hz', 'power_factor', 'raw_P', 'input_P')
AI_MEASUREMENTS = ('mean_power_w', 'score_w', 'threshold_w')
V2_CLASSES = ('no_load', 'adapter', 'unknown', 'fan', 'high_power', 'unnormal', 'unavailable', 'UNKNOWN')


def numeric(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def normalize(data):
    if not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] not in (1, 2):
        raise ValueError('expected Node A schema_version=1 or 2')
    result = dict(data)
    v2 = result['schema_version'] == 2
    if v2 and (result.get('model') != 'fan-adapter-v2' or result.get('model_scope') != 'fan_adapter'):
        raise ValueError('schema 2 requires model=fan-adapter-v2, model_scope=fan_adapter')
    if v2:
        # The v2 model has no score/threshold feature. Do not manufacture one.
        result['score_w'] = result['threshold_w'] = 'UNKNOWN'
    # Model scope is not a classification result. Optional additions keep schema 1 compatible.
    result.setdefault('load_class', 'UNKNOWN')
    result.setdefault('classification_valid', False)
    result.setdefault('classifier_model', 'UNKNOWN')
    result.setdefault('transition_count', 'UNKNOWN')
    result.setdefault('high_power_limit_w', 'UNKNOWN')
    result.setdefault('ai_status', 'ready' if result.get('decision_valid') is True else 'UNKNOWN')
    result.setdefault('buzzer_muted', 'UNKNOWN')
    result.setdefault('buzzer_active', 'UNKNOWN')
    result.setdefault('node_b_absence_ms', 'UNKNOWN')
    for key, value in result.items():
        if type(value) not in (str, bool, int, float) or (type(value) in (int, float) and not numeric(value)):
            raise ValueError('expected finite scalar telemetry: ' + key)
    for key in ('uptime_ms', 'sequence', 'channel_id'):
        if type(result.get(key)) is not int or result[key] < 0:
            raise ValueError('invalid ' + key)
    for key in ('valid', 'decision_valid', 'presence_valid', 'lux_valid'):
        if type(result.get(key)) is not bool:
            raise ValueError('invalid ' + key)
    for key in ('source', 'model', 'model_scope'):
        if not isinstance(result.get(key), str):
            raise ValueError('invalid ' + key)
    if not isinstance(result['ai_status'], str):
        raise ValueError('invalid ai_status')
    allowed_classes = V2_CLASSES if v2 else ('FAN', 'ADAPTER', 'OFF', 'OTHER', 'UNKNOWN')
    if result['load_class'] not in allowed_classes:
        raise ValueError('invalid load_class')
    if type(result['classification_valid']) is not bool or not isinstance(result['classifier_model'], str):
        raise ValueError('invalid classification metadata')
    count = result['transition_count']
    if count != 'UNKNOWN' and (not numeric(count) or count < 0 or int(count) != count or (v2 and count > 7)):
        raise ValueError('invalid transition_count')
    if count != 'UNKNOWN':
        result['transition_count'] = int(count)
    limit = result['high_power_limit_w']
    if limit != 'UNKNOWN' and (type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0):
        raise ValueError('invalid high_power_limit_w')
    if result['buzzer_muted'] != 'UNKNOWN' and type(result['buzzer_muted']) is not bool:
        raise ValueError('invalid buzzer_muted')
    if result['buzzer_active'] != 'UNKNOWN' and type(result['buzzer_active']) is not bool:
        raise ValueError('invalid buzzer_active')
    absence = result['node_b_absence_ms']
    if absence != 'UNKNOWN' and (type(absence) not in (int, float) or absence < 0):
        raise ValueError('invalid node_b_absence_ms')
    if result.get('node_b_status') not in ('ONLINE', 'STALE', 'WAITING'):
        raise ValueError('invalid node_b_status')
    for key in MEASUREMENTS + AI_MEASUREMENTS + ('lux',):
        value = result.get(key)
        if value != 'UNKNOWN' and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError('invalid ' + key)
    if not result['valid']:
        for key in MEASUREMENTS:
            result[key] = 'UNKNOWN'
    else:
        if any(type(result[k]) not in (int, float) for k in MEASUREMENTS):
            raise ValueError('valid PZEM sample requires numeric measurements')
        if result['raw_P'] != result['power_w']:
            raise ValueError('raw_P must equal measured power_w')
        if result['source'] == 'PZEM_REAL' and result['input_P'] != result['raw_P']:
            raise ValueError('PZEM_REAL input_P must equal raw_P')
    model_ready = (numeric(result['mean_power_w']) and numeric(result['high_power_limit_w'])
                   and result['transition_count'] != 'UNKNOWN'
                   and result['load_class'] not in ('UNKNOWN', 'unavailable')) if v2 else (
                       result['model'] == 'fan-high-power-v1' and result['model_scope'] == 'fan'
                       and all(numeric(result[k]) for k in AI_MEASUREMENTS))
    result['decision_valid'] = (result['valid'] and result['decision_valid']
                                and result['ai_status'] == 'ready'
                                and result['channel_id'] == 1
                                and model_ready)
    if not result['decision_valid']:
        result['alarm'] = 'UNKNOWN'
        result['high_power_limit_w'] = 'UNKNOWN'
        for key in AI_MEASUREMENTS:
            result[key] = 'UNKNOWN'
    elif type(result.get('alarm')) is not int or result['alarm'] not in (0, 1):
        raise ValueError('invalid alarm')
    if v2:
        # These flags are derived from the supplied v2 contract, not from watts.
        # high_power/unnormal describe an abnormal state, not appliance identity.
        result['classification_valid'] = (result['decision_valid']
            and result['load_class'] in ('fan', 'adapter', 'no_load')
            and data.get('classification_valid', True) is True)
        result['classifier_model'] = result['model'] if result['decision_valid'] else 'UNKNOWN'
        if not result['decision_valid']:
            result['load_class'] = result['transition_count'] = 'UNKNOWN'
    else:
        result['classification_valid'] = (result['valid'] and result['classification_valid']
                                           and result['classifier_model'] not in ('', 'UNKNOWN')
                                           and result['load_class'] != 'UNKNOWN')
        if not result['classification_valid']:
            result['load_class'] = 'UNKNOWN'
            result['transition_count'] = 'UNKNOWN'
    for flag, key in (('presence_valid', 'presence'), ('lux_valid', 'lux')):
        result[flag] = result[flag] and result['node_b_status'] == 'ONLINE'
        if not result[flag]:
            result[key] = 'UNKNOWN'
    if result['presence_valid'] and type(result.get('presence')) is not bool:
        raise ValueError('invalid presence')
    if not result['presence_valid'] or result['presence'] is not False:
        result['node_b_absence_ms'] = 'UNKNOWN'
    if result['lux_valid'] and type(result['lux']) not in (int, float):
        raise ValueError('invalid lux')
    return result


def parse_line(line):
    # Only parse the dedicated exporter, never infer decisions from debug logs.
    if not line.startswith('SEG_JSON,'):
        return None
    return normalize(json.loads(line[len('SEG_JSON,'):]))


def stale(last):
    result = dict(last)
    result.update(valid=False, decision_valid=False, presence_valid=False,
                  lux_valid=False, node_b_status='STALE', node_a_status='STALE',
                  alarm='UNKNOWN', presence='UNKNOWN', lux='UNKNOWN')
    result.update(classification_valid=False, load_class='UNKNOWN',
                  transition_count='UNKNOWN', high_power_limit_w='UNKNOWN',
                  ai_status='STALE', buzzer_muted='UNKNOWN', buzzer_active='UNKNOWN',
                  node_b_absence_ms='UNKNOWN',
                  fan_waste_state='UNKNOWN', abnormal_consumption_state='UNKNOWN',
                  fan_absence_seconds=0)
    for key in MEASUREMENTS + AI_MEASUREMENTS:
        result[key] = 'UNKNOWN'
    return result
