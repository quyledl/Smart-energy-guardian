"""Supplemental reproducible calibration/collection/export; not original M2 training code."""
import argparse, csv, json, math, hashlib, struct
from collections import Counter, defaultdict, deque
from pathlib import Path
from datetime import datetime, timezone

def f32(x):
    return struct.unpack('f', struct.pack('f', x))[0]

def read_sessions(root, model):
    sessions = defaultdict(list)
    for name, expected in model['source_sha256'].items():
        matches = list(root.rglob(Path(name).name))
        if len(matches) != 1:
            raise ValueError(f'Expected exactly one file: {name}')
        path = matches[0]
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Original dataset hash mismatch: {path}')
        with path.open(encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                sessions[(r['session_id'], r['channel_id'])].append(r)
    return sessions

def windows(rows):
    q = deque(maxlen=8)
    prev = None
    for r in rows:
        t, s = int(r['timestamp_ms']), int(r['sequence'])
        w = float(r['power_w'])
        if r['valid'] != '1' or not math.isfinite(w) or w < 0:
            q.clear(); prev = None; continue
        if prev:
            dt, ds = t-prev[0], (s-prev[1]) % 2**32
            if dt <= 0 or ds == 0 or ds >= 2**31:
                q.clear(); prev = None; continue
            if ds != 1 or not 1500 <= dt <= 2500: q.clear()
        prev = (t,s); q.append(f32(w))
        if len(q) == 8: yield f32(sum(q)/8), tuple(q)

def classify(mean, values, m):
    states = [w > m['transition_high_w'] for w in values
              if w < m['transition_low_w'] or w > m['transition_high_w']]
    transitions = sum(a != b for a,b in zip(states,states[1:]))
    label = ('unnormal' if transitions >= m['min_transitions'] else
             'no_load' if mean <= m['no_load_max_w'] else
             'adapter' if mean <= m['adapter_max_w'] else
             'unknown' if mean < m['fan_min_w'] else
             'fan' if mean <= m['high_power_limit_w'] else 'high_power')
    return label

def export_header(m):
    float_fields = {'kNoLoadMaxW':'no_load_max_w','kAdapterMaxW':'adapter_max_w',
                    'kFanMinW':'fan_min_w','kHighPowerLimitW':'high_power_limit_w',
                    'kTransitionLowW':'transition_low_w','kTransitionHighW':'transition_high_w'}
    ints = {'kWindowSamples':'window_samples','kStrideSamples':'stride_samples',
            'kEnterWindows':'enter_windows','kClearWindows':'clear_windows',
            'kMinTransitions':'min_transitions'}
    lines = ['#pragma once','// Supplementary reproducible export; not original M2 script.',
             'namespace energy_ai { namespace model {',
             'constexpr char kVersion[] = "fan-adapter-reconstructed-v1";']
    for k,v in float_fields.items(): lines.append(f'constexpr float {k} = {float(m[v])!r}f;')
    for k,v in ints.items(): lines.append(f'constexpr unsigned {k} = {int(m[v])};')
    return '\n'.join(lines+['constexpr unsigned kMinDtMs = 1500;',
                             'constexpr unsigned kMaxDtMs = 2500;', '} }',''])

def train(a):
    model = json.loads(a.model.read_text(encoding='utf-8'))
    sessions = read_sessions(a.datasets, model)
    synth = dict(model)
    meta = {(s['session_id'],s['channel_id']):s for s in model['sessions']}
    if set(meta) != set(sessions): raise ValueError('Session metadata mismatch')
    ref = defaultdict(list); results = []
    for key, rows in sessions.items():
        m = meta[key]; w = list(windows(rows))
        if m['split'] == 'reference': ref[m['expected_class']].extend(mean for mean,_ in w)
        results.append((key,m,rows,w))
    bands = {k:[min(ref[k]),max(ref[k])] for k in ('no_load','adapter','fan')}
    n,a_band,f = bands['no_load'],bands['adapter'],bands['fan']
    if not n[1] < a_band[0] <= a_band[1] < f[0]: raise ValueError('Reference bands overlap')
    # Reconstructed calibration: midpoint + two quarter-gap boundaries.
    # The high-power ceiling and transition parameters remain supplied design constants.
    gap = f[0]-a_band[1]
    synth.update(version='fan-adapter-reconstructed-v1',reference_bands_w=bands,
                 no_load_max_w=f32((n[1]+a_band[0])/2),
                 adapter_max_w=f32(a_band[1]+gap/4),
                 fan_min_w=f32(f[0]-gap/4))
    synth['provenance_note'] = ('Independent supplemental calibration using original reference split; '
        'high_power_limit_w and transition/hysteresis settings retained from handed-off model; '
        'not the original training algorithm.')
    report = {'reference_bands_w':bands,'rows':sum(len(r) for r in sessions.values()),
              'reference_windows':{k:len(v) for k,v in ref.items()},
              'thresholds':{k:{'reconstructed':synth[k],'original':model[k],
                              'absolute_difference':abs(synth[k]-model[k])}
              for k in ('no_load_max_w','adapter_max_w','fan_min_w','high_power_limit_w')},
              'sessions':[], 'validation':{'windows':0,'correct':0,'confusion':{}}}
    confusion = defaultdict(Counter)
    for key,m,rows,w in results:
        counts = Counter(classify(mean,v,synth) for mean,v in w)
        report['sessions'].append({'session_id':key[0], 'channel':key[1],
            'split':m['split'],'expected':m['expected_class'],'rows':len(rows),
            'windows':len(w),'predictions':dict(counts)})
        if m['split']=='validation':
            exp=m['expected_class']; confusion[exp].update(counts)
            report['validation']['windows']+=len(w)
            report['validation']['correct']+=counts[exp]
    val=report['validation']; val['confusion']={k:dict(v) for k,v in confusion.items()}
    val['window_accuracy']=val['correct']/val['windows'] if val['windows'] else None
    report['limitations']=['Overlapping windows are correlated; not independent test observations.',
       'Interruption session is unreviewed replay, not ground truth; no accuracy claim for anomaly detection.',
       'High-power ceiling is inherited, not independently trained.']
    # Refuse to overwrite the running firmware or any existing result.
    a.out.mkdir(parents=True,exist_ok=False)
    for name,data in [('model.json',synth),('calibration_report.json',report)]:
        (a.out/name).write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    (a.out/'model_data.h').write_text(export_header(synth),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['rows','reference_bands_w','thresholds','validation']},indent=2))

FIELDS = ['session_id','timestamp_ms','sequence','channel_id','voltage_v','current_a',
          'power_w','energy_kwh','frequency_hz','power_factor','valid','scenario_id',
          'load_state','label','received_at_utc']
def capture(a):
    sid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    # Live capture and replay are explicitly distinguished by session prefix.
    if a.log: sid='REPLAY_'+sid
    if a.port:
        import serial
        stream=serial.Serial(a.port,115200,timeout=1)
        source=None
    else:
        stream=a.log.open('rb'); source=iter(stream)
    count=0
    buffer = b""
    try:
        with a.out.open('x',encoding='utf-8',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS); writer.writeheader()
            while count<a.samples:
                raw=stream.readline() if a.port else next(source,None)
                if raw is None: break
                if a.port:
                    if not raw:
                        continue
                    buffer += raw
                    if not buffer.endswith(b"\n"):
                        continue
                    raw = buffer
                    buffer = b""
                line=raw.decode('utf-8',errors='replace').strip()
                if not line.startswith('SEG_JSON,'): continue
                try:
                    d=json.loads(line[len('SEG_JSON,'):])
                    if d.get('source')!='PZEM_REAL' or d.get('schema_version')!=2: continue
                    if d.get('valid') is not True and d.get('valid') is not False: continue
                    row={k:d.get(k) for k in FIELDS[2:10]}
                    row.update(session_id=sid,timestamp_ms=int(d['uptime_ms']),
                               sequence=int(d['sequence']),channel_id=int(d['channel_id']),
                               valid=int(d['valid']),scenario_id=a.scenario,
                               load_state=a.load_state,label=a.label,
                               received_at_utc=datetime.now(timezone.utc).isoformat())
                    # Invalid readings preserve row but must never become valid training samples.
                    if not d['valid'] and row['power_w'] is None: row['power_w']=0
                    if not math.isfinite(float(row['power_w'])) or float(row['power_w'])<0: continue
                except (ValueError,TypeError,KeyError,AttributeError): continue
                writer.writerow(row); f.flush(); count+=1
                print(f'{count}/{a.samples} P={row["power_w"]} W valid={row["valid"]}')
    except KeyboardInterrupt: print('Capture stopped by user')
    finally: stream.close()
    print(f'Saved {count} rows to {a.out}; replay={bool(a.log)}')

def main():
    p=argparse.ArgumentParser(description=__doc__); subs=p.add_subparsers(required=True)
    t=subs.add_parser('train'); t.add_argument('--datasets',type=Path,required=True)
    t.add_argument('--model',type=Path,required=True); t.add_argument('--out',type=Path,required=True)
    t.set_defaults(fn=train)
    c=subs.add_parser('collect'); src=c.add_mutually_exclusive_group(required=True)
    src.add_argument('--port'); src.add_argument('--log',type=Path)
    c.add_argument('--out',type=Path,required=True); c.add_argument('--samples',type=int,default=150)
    c.add_argument('--scenario',required=True); c.add_argument('--load-state',default='unspecified')
    c.add_argument('--label',default='unlabeled'); c.set_defaults(fn=capture)
    a=p.parse_args()
    if getattr(a,'samples',1)<1: p.error('samples must be positive')
    a.fn(a)
if __name__=='__main__': main()
