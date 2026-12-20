"""Generate reviewable ThingsBoard/CoreIOT imports and the local HTML from sources.

No credentials or running cloud service required. Run from any working directory.
"""
import json
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / 'dashboard'
CORE = ROOT / 'coreiot'


def read(name):
    return (DASH / name).read_text(encoding='utf-8')


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def uid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'seg.local/' + name))


def generate_dashboard():
    fields = json.loads(read('telemetry_fields.json'))
    view, css, mute = read('telemetry_view.js'), read('telemetry_view.css'), read('mute_control.js')
    latest_script = view + '''
var segData = {}, segUpdate, segTimer;
self.onInit = function() {
    segUpdate = segCreateView(self.ctx.$container[0].querySelector('.seg-root'), self.ctx.settings.fields);
    self.onDataUpdated();
    segTimer = setInterval(function() { segUpdate(segData); }, 1000);
};
self.onDataUpdated = function() {
    segData = {};
    (self.ctx.data || []).forEach(function(series) {
        if (series.data && series.data.length) segData[series.dataKey.name] = series.data[series.data.length - 1][1];
    });
    if (segUpdate) segUpdate(segData);
};
self.typeParameters = function() { return {maxDatasources: 1, singleEntity: true}; };
self.onDestroy = function() { clearInterval(segTimer); };
'''
    rpc_script = mute + '''
var segSubscription;
self.onInit = function() {
    segMuteControl(self.ctx.$container[0].querySelector('.seg-rpc'), function(method, params) {
        return new Promise(function(resolve, reject) {
            segSubscription = self.ctx.controlApi.sendTwoWayCommand(method, params, 15000).subscribe(resolve, reject);
        });
    });
};
self.onDestroy = function() {
    if (segSubscription) segSubscription.unsubscribe();
    self.ctx.controlApi.completedCommand();
};
'''
    widget_types = []
    for alias, kind, script, html in [
        ('telemetry', 'latest', latest_script, '<div class="seg-root"></div>'),
        ('mute_ack', 'rpc', rpc_script, '<div class="seg-rpc"></div>')]:
        descriptor = dict(type=kind, sizeX=24 if kind == 'latest' else 12,
                          sizeY=20 if kind == 'latest' else 4, resources=[],
                          templateHtml=html, templateCss=css, controllerScript=script,
                          settingsSchema='{}', dataKeySettingsSchema='{}',
                          defaultConfig=json.dumps(dict(settings={'fields': fields} if kind == 'latest' else {},
                              datasources=[], targetDeviceAliases=[], showTitle=True, title='Smart Energy Guardian')))
        widget_type = dict(fqn='seg_guardian.' + alias, alias=alias,
                           name='SEG Telemetry' if kind == 'latest' else 'SEG Mute with ACK',
                           deprecated=False, descriptor=descriptor)
        widget_types.append(widget_type)
        write(DASH / (alias + '_widget.json'), widget_type)
    write(DASH / 'seg_widgets_bundle.json', dict(widgetsBundle=dict(alias='seg_guardian', title='Smart Energy Guardian',
          description='Telemetry and two-way mute with device ACK', image=None), widgetTypes=widget_types))
    device_alias = uid('device')
    widgets, positions = {}, {}
    for alias, kind, height, row in [('telemetry', 'latest', 26, 0), ('mute_ack', 'rpc', 5, 26)]:
        widget_id = uid(alias)
        config = dict(showTitle=True, title='Telemetry · Node A + Node B' if kind == 'latest' else 'Mute Buzzer · ACK',
                      backgroundColor='#f4f7fb', color='#1d2939', padding='0px',
                      settings={'fields': fields} if kind == 'latest' else {},
                      useDashboardTimewindow=True, showLegend=False, actions={},
                      enableFullscreen=True, dropShadow=False)
        if kind == 'latest':
            config['datasources'] = [dict(type='entity', name='Smart Energy Guardian', entityAliasId=device_alias,
                dataKeys=[dict(name=k, type='timeseries', label=label, color='#2457a7', settings={}) for k, label, unit in fields])]
        else:
            config['targetDeviceAliases'] = [device_alias]
        widgets[widget_id] = dict(id=widget_id, type=kind, sizeX=24, sizeY=height, row=row, col=0,
            isSystemType=False, bundleAlias='seg_guardian', typeAlias=alias,
            typeFullFqn='tenant.seg_guardian.' + alias, config=config)
        positions[widget_id] = dict(sizeX=24, sizeY=height, row=row, col=0)
    dashboard = dict(title='Smart Energy Guardian', image=None, configuration=dict(
        description='One Node A device; Node B is relayed by ESP-NOW. UNKNOWN is explicit.', widgets=widgets,
        states={'default': dict(name='Smart Energy Guardian', root=True, layouts={'main':dict(widgets=positions,
            gridSettings=dict(columns=24, margin=12, backgroundColor='#f4f7fb', autoFillHeight=False,
                              mobileAutoFillHeight=False, mobileRowHeight=70, outerMargin=True))})},
        entityAliases={device_alias:dict(id=device_alias, alias='SEG Node A', filter=dict(type='entityName',
            entityType='DEVICE', entityNameFilter='SMART_ENERGY_DEMO', resolveMultiple=False))},
        timewindow=dict(selectedTab=0, realtime=dict(timewindowMs=60000), aggregation=dict(type='NONE', limit=200)),
        settings=dict(stateControllerId='entity', showTitle=True, showDashboardsSelect=False, showEntitiesSelect=False)))
    write(DASH / 'smart_energy_guardian_dashboard.json', dashboard)
    local_script = view + '\n' + mute + '\nvar segFields = ' + json.dumps(fields, ensure_ascii=False) + ''';
var segLatest = {}, updateView = segCreateView(document.querySelector('.seg-root'), segFields);
segMuteControl(document.querySelector('.seg-rpc'), async function(method, params) {
    var response = await fetch('/api/rpc', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({method:method, params:params})});
    var body = await response.json();
    if (!response.ok) throw new Error(body.detail || 'HTTP ' + response.status);
    return body.result;
});
async function refresh() {
    try {
        var response = await fetch('/api/energy', {cache:'no-store'});
        if (!response.ok) throw new Error('HTTP ' + response.status);
        segLatest = await response.json();
    } catch (error) { segLatest = {}; }
    updateView(segLatest);
}
refresh(); setInterval(refresh, 2000); setInterval(function() {updateView(segLatest);}, 1000);
'''
    html = '''<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Energy Guardian</title><style>body{margin:0;background:#f4f7fb}main{max-width:1280px;margin:24px auto}h1{font:700 28px system-ui;padding:0 12px}''' + css + '''</style></head>
<body><main><h1>Smart Energy Guardian</h1><div class="seg-rpc"></div><div class="seg-root"></div></main><script>''' + local_script + '</script></body></html>\n'
    (ROOT / 'iot/backend/static/index.html').write_text(html, encoding='utf-8')


def generate_rules():
    nodes, connections = [], []
    def node(name, java_type, configuration, x, y):
        nodes.append(dict(type='org.thingsboard.rule.engine.' + java_type, name=name, debugMode=False,
                          singletonMode=False, configuration=configuration, additionalInfo=dict(layoutX=x, layoutY=y)))
        return len(nodes) - 1
    def edge(source, target, relation='True'):
        connections.append(dict(fromIndex=source, toIndex=target, type=relation))
    gate = node('Telemetry only', 'filter.TbJsFilterNode', dict(scriptLang='JS', jsScript="return msgType === 'POST_TELEMETRY_REQUEST';"), 100, 100)
    save = node('Save telemetry', 'telemetry.TbMsgTimeseriesNode', dict(defaultTTL=0), 360, 100)
    edge(gate, save)
    fresh = "var age = Date.now() - Number(msg.gateway_rx_ts_ms); return age >= -1000 && age <= 6000 && msg.node_a_status === 'ONLINE' && msg.valid === true && msg.source === 'PZEM_REAL'"
    supported = " && ((msg.schema_version === 1 && msg.model === 'fan-high-power-v1' && msg.model_scope === 'fan') || (msg.schema_version === 2 && msg.model === 'fan-adapter-v2' && msg.model_scope === 'fan_adapter'))"
    abnormal = supported + " && msg.decision_valid === true && msg.ai_status === 'ready' && msg.channel_id === 1"
    waste = supported + " && msg.channel_id === 1 && msg.node_b_status === 'ONLINE' && msg.presence_valid === true"
    classified = " && msg.classification_valid === true && msg.classifier_model && msg.classifier_model !== 'UNKNOWN'"
    is_fan = "(msg.load_class === 'fan' || msg.load_class === 'FAN')"
    details = "return {source:msg.source, model:msg.model, classifier_model:msg.classifier_model, load_class:msg.load_class, mean_power_w:msg.mean_power_w, high_power_limit_w:msg.high_power_limit_w, transition_count:msg.transition_count, alarm:msg.alarm, presence:msg.presence, node_b_status:msg.node_b_status, fan_absence_seconds:msg.fan_absence_seconds, gateway_rx_ts_ms:msg.gateway_rx_ts_ms};"
    for alarm_type, extra, active, clear, severity, y in [
        ('ABNORMAL_CONSUMPTION', abnormal, " && msg.alarm === 1 && msg.abnormal_consumption_state === 'ACTIVE';",
         " && msg.alarm === 0 && msg.abnormal_consumption_state === 'CLEAR';", 'MAJOR', 250),
        ('FAN_ENERGY_WASTE', waste, classified + " && (msg.schema_version === 1 || (msg.decision_valid === true && msg.ai_status === 'ready')) && " + is_fan + " && msg.presence === false && typeof msg.node_b_absence_ms === 'number' && msg.node_b_absence_ms >= 30000 && Number(msg.fan_absence_seconds) >= 30 && msg.fan_waste_state === 'ACTIVE';",
         " && msg.fan_waste_state === 'CLEAR' && (msg.presence === true || (msg.classification_valid === true && (msg.load_class === 'adapter' || msg.load_class === 'no_load' || msg.load_class === 'ADAPTER' || msg.load_class === 'OFF' || msg.load_class === 'OTHER')));", 'WARNING', 550)]:
        active_filter = node(alarm_type + ' active?', 'filter.TbJsFilterNode', dict(scriptLang='JS', jsScript=fresh + extra + active), 600, y)
        clear_filter = node(alarm_type + ' clear?', 'filter.TbJsFilterNode', dict(scriptLang='JS', jsScript=fresh + extra + clear), 600, y+130)
        create_config = dict(scriptLang='JS', alarmType=alarm_type, severity=severity,
            propagate=False, propagateToOwner=False, propagateToOwnerHierarchy=False,
            relationTypes=[], useMessageAlarmData=False, alarmDetailsBuildJs=details)
        create = node('Create ' + alarm_type, 'action.TbCreateAlarmNode', create_config, 950, y)
        clear_node = node('Clear ' + alarm_type, 'action.TbClearAlarmNode',
            dict(scriptLang='JS', alarmType=alarm_type, alarmDetailsBuildJs=details), 950, y+130)
        edge(save, active_filter, 'Success'); edge(save, clear_filter, 'Success')
        edge(active_filter, create); edge(clear_filter, clear_node)
    write(CORE / 'smart_energy_guardian_rule_chain.json', dict(
        ruleChain=dict(name='SEG AI anomaly and fan waste', type='CORE', root=False, debugMode=False,
                       configuration=None, additionalInfo=dict(description='Two independent alarm types. UNKNOWN does not clear.')),
        metadata=dict(firstNodeIndex=gate, nodes=nodes, connections=connections, ruleChainConnections=[])))


if __name__ == '__main__':
    generate_dashboard()
    generate_rules()
    print('Generated dashboard, widget bundle, Rule Chain and local HTML.')
