/* send(method, params) returns a Promise resolving to the bare device ACK. */
function segMuteControl(container, send) {
    container.innerHTML = '';
    var heading = document.createElement('h3');
    heading.textContent = 'Mute Buzzer · Node A';
    container.appendChild(heading);
    var reply = document.createElement('p');
    reply.className = 'seg-reply';
    reply.textContent = 'Chưa xác nhận trạng thái. Nhấn Đọc trạng thái để lấy ACK từ Node A.';
    var busy = false;
    var buttons = [];
    [['Tắt tiếng còi', 'setStateMUTE', true], ['Cho phép còi', 'setStateMUTE', false],
     ['Đọc trạng thái', 'getStateMUTE', null]].forEach(function(action) {
        var button = document.createElement('button');
        button.type = 'button'; button.textContent = action[0];
        buttons.push(button); container.appendChild(button);
        button.onclick = async function() {
            if (busy) return;
            busy = true; buttons.forEach(function(b) { b.disabled = true; });
            reply.textContent = 'Đang chờ ACK từ Node A…';
            try {
                var result = await send(action[1], action[2]);
                if (typeof result !== 'boolean') throw new Error(result && result.error || 'ACK không hợp lệ');
                reply.textContent = 'ACK Node A: ' + (result ? 'đã tắt tiếng còi' : 'đã cho phép còi theo cảnh báo') +
                    ' · ' + new Date().toLocaleTimeString('vi-VN');
            } catch (error) {
                reply.textContent = 'UNKNOWN · ' + (error.message || error.statusText || 'Không nhận được ACK') +
                    '. Đọc lại trạng thái sau khi kết nối phục hồi.';
            } finally {
                busy = false; buttons.forEach(function(b) { b.disabled = false; });
            }
        };
    });
    container.appendChild(reply);
}
