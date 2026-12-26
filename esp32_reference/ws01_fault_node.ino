/*
 * FixPoint Reference ESP32 Firmware — Workstation WS-01 Fault Node
 * Course: MITM 5423 Pervasive Media Computing (Assignment 2 Reference)
 *
 * Security: Never hard-code Wi-Fi or MQTT credentials here.
 * Copy secrets.h.example -> secrets.h (excluded via .gitignore).
 *
 * Features:
 *   - Publishes MQTT QoS 1 retained fault JSON on fixpoint/line1/ws01/fault
 *   - Publishes 5-second heartbeat on fixpoint/line1/ws01/heartbeat
 *   - Arms MQTT Last Will & Testament (LWT) on fixpoint/line1/ws01/status
 *   - 3 pushbuttons: GPIO 12 (Fault E-217), GPIO 14 (Fault E-104), GPIO 27 (Clear)
 *   - 2 LEDs: GPIO 26 (Red Fault LED), GPIO 25 (Green Online LED)
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include "secrets.h"

const int PIN_BTN_E217  = 12;
const int PIN_BTN_E104  = 14;
const int PIN_BTN_CLEAR = 27;
const int PIN_LED_FAULT = 26;
const int PIN_LED_OK    = 25;

WiFiClient espClient;
PubSubClient mqtt(espClient);

String activeFault = "";
unsigned long lastHeartbeat = 0;

void publishFault(const String& code) {
  activeFault = code;
  bool hasFault = code.length() > 0;
  digitalWrite(PIN_LED_FAULT, hasFault ? HIGH : LOW);

  String payload = "{\"ws\":\"WS-01\",\"model\":\"SMT-P1\",\"fault_code\":";
  payload += hasFault ? ("\"" + code + "\"") : "null";
  payload += ",\"state\":";
  payload += hasFault ? "\"stopped\"" : "\"running\"";
  payload += "}";

  mqtt.publish("fixpoint/line1/ws01/fault", payload.c_str(), true);
}

void ensureMqtt() {
  while (!mqtt.connected()) {
    const char* lwtTopic = "fixpoint/line1/ws01/status";
    const char* lwtMsg   = "{\"ws\":\"WS-01\",\"state\":\"offline\",\"lwt\":true}";
    if (mqtt.connect("esp32-ws01", MQTT_USER, MQTT_PASS, lwtTopic, 1, true, lwtMsg)) {
      mqtt.publish(lwtTopic, "{\"ws\":\"WS-01\",\"state\":\"online\"}", true);
      digitalWrite(PIN_LED_OK, HIGH);
    } else {
      digitalWrite(PIN_LED_OK, LOW);
      delay(2000);
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BTN_E217, INPUT_PULLUP);
  pinMode(PIN_BTN_E104, INPUT_PULLUP);
  pinMode(PIN_BTN_CLEAR, INPUT_PULLUP);
  pinMode(PIN_LED_FAULT, OUTPUT);
  pinMode(PIN_LED_OK, OUTPUT);

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
  }
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
}

void loop() {
  ensureMqtt();
  mqtt.loop();

  if (digitalRead(PIN_BTN_E217) == LOW) {
    publishFault("E-217");
    delay(350);
  } else if (digitalRead(PIN_BTN_E104) == LOW) {
    publishFault("E-104");
    delay(350);
  } else if (digitalRead(PIN_BTN_CLEAR) == LOW) {
    publishFault("");
    delay(350);
  }

  unsigned long now = millis();
  if (now - lastHeartbeat >= 5000) {
    lastHeartbeat = now;
    String hb = "{\"ws\":\"WS-01\",\"state\":\"" + String(activeFault.length() ? "stopped" : "running") + "\"}";
    mqtt.publish("fixpoint/line1/ws01/heartbeat", hb.c_str(), false);
  }
}
