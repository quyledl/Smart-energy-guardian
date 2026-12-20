/* Shared by the local dashboard and the exported ThingsBoard latest widget. */
function segBoolean(value) {
    if (value === true || value === 'true') return true;
    if (value === false || value === 'false') return false;
    return undefined;
}

function segFresh(data, now) {
    var stamp = Number(data.gateway_rx_ts_ms);
    return Number.isFinite(stamp) && stamp > 0 && now - stamp >= -1000 &&
        now - stamp <= 6000 && data.node_a_status === 'ONLINE';
}

function segDisplay(data, key, unit, now) {
    var fresh = segFresh(data, now);
    var value = data[key];
    if (!fresh) {
        if (key === 'node_a_status' || key === 'node_b_status') return 'STALE';
        return 'UNKNOWN';
    }
    var valid = segBoolean(data.valid) === true;
    var decision = valid && segBoolean(data.decision_valid) === true;
    var classified = valid && segBoolean(data.classification_valid) === true;
    var v2Result = decision && Number(data.schema_version) === 2 && data.model === 'fan-adapter-v2';
    if (['power_w','voltage_v','current_a','energy_kwh','frequency_hz','power_factor','raw_P','input_P'].indexOf(key) >= 0 && !valid) value = 'UNKNOWN';
    if (['mean_power_w','score_w','threshold_w','high_power_limit_w','alarm'].indexOf(key) >= 0 && !decision) value = 'UNKNOWN';
    if (['load_class','transition_count'].indexOf(key) >= 0 && !(classified || v2Result)) value = 'UNKNOWN';
    if (key === 'presence' && (data.node_b_status !== 'ONLINE' || segBoolean(data.presence_valid) !== true)) value = 'UNKNOWN';
    if (key === 'lux' && (data.node_b_status !== 'ONLINE' || segBoolean(data.lux_valid) !== true)) value = 'UNKNOWN';
    if (value === undefined || value === null || value === 'UNKNOWN') return 'UNKNOWN';
    if (key === 'presence') {
        var presence = segBoolean(value);
        return presence === true ? 'Có người' : presence === false ? 'Không có người' : 'UNKNOWN';
    }
    if (key === 'buzzer_muted') {
        var muted = segBoolean(value);
        return muted === true ? 'Đã tắt tiếng' : muted === false ? 'Cho phép còi' : 'UNKNOWN';
    }
    if (key === 'buzzer_active') {
        var active = segBoolean(value);
        return active === true ? 'Đang phát còi' : active === false ? 'Không phát còi' : 'UNKNOWN';
    }
    if (key === 'transition_count' && v2Result) return String(value) + '/7';
    if (unit) {
        var numeric = Number(value);
        if (!Number.isFinite(numeric) || typeof value === 'boolean' || value === '') return 'UNKNOWN';
        return numeric.toLocaleString('vi-VN', {maximumFractionDigits: key === 'energy_kwh' ? 6 : 2}) + ' ' + unit;
    }
    return String(value);
}

function segCreateView(container, fields) {
    container.innerHTML = '';
    var status = document.createElement('p');
    status.className = 'seg-status';
    container.appendChild(status);
    var grid = document.createElement('div');
    grid.className = 'seg-grid';
    container.appendChild(grid);
    var values = {};
    fields.forEach(function(field) {
        var card = document.createElement('article');
        var label = document.createElement('div');
        label.className = 'seg-label';
        label.textContent = field[1];
        var value = document.createElement('strong');
        value.textContent = 'UNKNOWN';
        var key = document.createElement('small');
        key.textContent = field[0];
        card.appendChild(label); card.appendChild(value); card.appendChild(key);
        grid.appendChild(card); values[field[0]] = value;
    });
    return function(data) {
        var now = Date.now();
        var fresh = segFresh(data, now);
        status.textContent = fresh ? 'Đang nhận dữ liệu • ' + (data.source || 'UNKNOWN') : 'Dữ liệu chưa có hoặc đã quá 6 giây • UNKNOWN';
        fields.forEach(function(field) {
            var text = segDisplay(data, field[0], field[2], now);
            values[field[0]].textContent = text;
            values[field[0]].className = text === 'ACTIVE' || text === '1' && field[0] === 'alarm' ? 'seg-active' : '';
        });
    };
}
