/* Actual firmware C with host GPIO/clock/RTOS stubs; no board/performance claims. */
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/usb_serial_jtag.h"
#include "cJSON.h"

static int64_t fake_us;
static int gpio_level = 1;
static int gpio_error;
static char last_ack[1024];
int64_t esp_timer_get_time(void) {return fake_us;}
SemaphoreHandle_t xSemaphoreCreateMutex(void) {return (void *)1;}
BaseType_t xSemaphoreTake(SemaphoreHandle_t mutex, uint32_t timeout) {(void)mutex;(void)timeout;return pdTRUE;}
void xSemaphoreGive(SemaphoreHandle_t mutex) {(void)mutex;}
BaseType_t xTaskCreate(void (*function)(void *), const char *name, unsigned stack,
    void *parameters, unsigned priority, void *handle) {
    (void)function;(void)name;(void)stack;(void)parameters;(void)priority;(void)handle;return pdPASS;
}
void vTaskDelay(uint32_t ticks) {(void)ticks;}
esp_err_t gpio_set_level(int pin, int value) {(void)pin;if (gpio_error) return ESP_FAIL;gpio_level=value;return ESP_OK;}
esp_err_t gpio_reset_pin(int pin) {(void)pin;return ESP_OK;}
esp_err_t gpio_set_direction(int pin, int mode) {(void)pin;(void)mode;return ESP_OK;}
esp_err_t usb_serial_jtag_driver_install(const usb_serial_jtag_driver_config_t *config) {(void)config;return ESP_OK;}
esp_err_t usb_serial_jtag_driver_uninstall(void) {return ESP_OK;}
int usb_serial_jtag_read_bytes(void *buffer, size_t length, uint32_t ticks) {(void)buffer;(void)length;(void)ticks;return 0;}
void usb_serial_jtag_vfs_use_driver(void) {}
void usb_serial_jtag_vfs_use_nonblocking(void) {}
static int capture_printf(const char *format, ...) {
    char line[1024];va_list args;va_start(args,format);
    int count=vsnprintf(line,sizeof(line),format,args);va_end(args);
    if (strncmp(line,"SEG_ACK,",8)==0) snprintf(last_ack,sizeof(last_ack),"%s",line+8);
    return count;
}

#include "../iot/firmware/node_a/main/buzzer_control.c"
#define printf capture_printf
#include "../iot/firmware/node_a/main/rpc_handler.c"
#undef printf
#include "../iot/firmware/node_a/main/node_b_absence.h"

static void expect_ack(const char *command, const char *id, int value, bool error) {
    last_ack[0]='\0';rpc_handle_line(command);
    cJSON *ack=cJSON_Parse(last_ack);assert(cJSON_IsObject(ack));
    cJSON *request=cJSON_GetObjectItemCaseSensitive(ack,"request_id");
    assert(cJSON_IsString(request) && strcmp(request->valuestring,id)==0);
    cJSON *result=cJSON_GetObjectItemCaseSensitive(ack,"result");
    if (error) assert(cJSON_IsObject(result) && cJSON_IsString(cJSON_GetObjectItemCaseSensitive(result,"error")));
    else assert(cJSON_IsBool(result) && cJSON_IsTrue(result)==value);
    cJSON_Delete(ack);
}

int main(void) {
    assert(buzzer_control_init()==ESP_OK);
    assert(rpc_handler_init()==ESP_OK);
    assert(buzzer_control_set_alarm(true,true)==ESP_OK && buzzer_control_get_active());
    expect_ack("SEG_CMD,{\"request_id\":\"test-001\",\"method\":\"setStateMUTE\",\"params\":true}","test-001",1,false);
    assert(gpio_level==1 && !buzzer_control_get_active());
    expect_ack("SEG_CMD,{\"request_id\":\"test-002\",\"method\":\"getStateMUTE\",\"params\":null}","test-002",1,false);
    expect_ack("SEG_CMD,{\"request_id\":\"test-003\",\"method\":\"setStateMUTE\",\"params\":false}","test-003",0,false);
    assert(gpio_level==0 && buzzer_control_get_active());
    expect_ack("SEG_CMD,{\"request_id\":\"bad-1\",\"method\":\"setStateMUTE\",\"params\":\"true\"}","bad-1",0,true);
    expect_ack("SEG_CMD,{\"request_id\":\"bad-2\",\"method\":\"other\"}","bad-2",0,true);
    gpio_error=1;
    expect_ack("SEG_CMD,{\"request_id\":\"bad-3\",\"method\":\"setStateMUTE\",\"params\":true}","bad-3",0,true);
    gpio_error=0;assert(!buzzer_control_get_mute());
    assert(buzzer_control_set_alarm(false,true)==ESP_OK && !buzzer_control_get_active());
    assert(buzzer_control_set_alarm(true,true)==ESP_OK);
    fake_us=6000001;assert(!buzzer_control_get_active() && gpio_level==1);
    assert(buzzer_control_set_mute(true)==ESP_OK);
    assert(buzzer_control_set_mute(false)==ESP_OK && !buzzer_control_get_active());
    seg_b_data_t previous={0}, next={.boot_id=1,.sequence=0,.flags=SEG_B_PRESENCE_VALID,.radar_age_ms=0};
    uint64_t since=0;bool absent=node_b_update_absence(false,false,0,&previous,1000,&next,&since);
    assert(absent && since==1000);previous=next;next.sequence=1;
    absent=node_b_update_absence(true,absent,1000,&previous,3000,&next,&since);
    assert(absent && since==1000);previous=next;next.sequence=2;next.flags|=SEG_B_PRESENT;
    absent=node_b_update_absence(true,absent,3000,&previous,5000,&next,&since);
    assert(!absent);previous=next;next.sequence=3;next.flags=SEG_B_PRESENCE_VALID;
    absent=node_b_update_absence(true,absent,5000,&previous,7000,&next,&since);
    assert(absent && since==7000);previous=next;next.sequence=5;
    absent=node_b_update_absence(true,absent,7000,&previous,9000,&next,&since);
    assert(absent && since==9000);previous=next;next.sequence=6;next.boot_id=2;
    absent=node_b_update_absence(true,absent,9000,&previous,11000,&next,&since);
    assert(absent && since==11000);previous=next;next.sequence=7;
    absent=node_b_update_absence(true,absent,11000,&previous,15000,&next,&since);
    assert(absent && since==15000);
    puts("Firmware host checks passed: real RPC parser/ACK, mute, invalid/stale buzzer, B presence/reboot/gap history.");
}
