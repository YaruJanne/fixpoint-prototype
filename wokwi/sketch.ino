/*
 * FixPoint Wokwi Virtual ESP32 — Workstation WS-01 (SMT-P1 Pick-and-Place)
 * Course: MITM 5423 Pervasive Media Computing (Assignment 2)
 *
 * Connects over Wokwi-GUEST Wi-Fi to your shared Cloud MQTT Broker:
 *   - Recommended (Rubric-Aligned Auth + TLS): HiveMQ Cloud Free (USE_TLS 1, port 8883)
 *   - Quick Open Test (No Signup):             broker.emqx.io   (USE_TLS 0, port 1883)
 *
 * Buttons:
 *   GPIO 12 (Red)    -> Publish Fault E-217 (Nozzle Pickup Error)
 *   GPIO 14 (Yellow) -> Publish Fault E-104 (Feeder Jam test)
 *   GPIO 27 (Green)  -> Clear Fault / Reset Machine to Normal
 *
 * Stopping the Wokwi simulation abruptly triggers the broker's real MQTT
 * Last Will and Testament (LWT) on fixpoint/line1/ws01/status!
 *
 * AI assistance acknowledged per MITM 5423 Assignment 2 Section 7.
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ============================================================================
// 1. MQTT BROKER CONFIGURATION (Edit for your broker — never commit passwords!)
// ============================================================================
// Set USE_TLS to 0 for broker.emqx.io (matches your MQTTX Web default),
// or 1 for HiveMQ Cloud Free (port 8883 + username/password).
#define USE_TLS 0

const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";

#if USE_TLS
  // Replace with YOUR HiveMQ Cloud Free cluster URL & credentials
  const char* MQTT_HOST = "YOUR-CLUSTER.s1.eu.hivemq.cloud";
  const int   MQTT_PORT = 8883;
  const char* MQTT_USER = "YOUR_HIVEMQ_USERNAME";
  const char* MQTT_PASS = "YOUR_HIVEMQ_PASSWORD";
  WiFiClientSecure netClient;
#else
  // Quick no-account test broker (note: use HiveMQ Cloud with auth for final demo!)
  const char* MQTT_HOST = "broker.emqx.io";
  const int   MQTT_PORT = 1883;
  const char* MQTT_USER = "";
  const char* MQTT_PASS = "";
  WiFiClient netClient;
#endif

// ============================================================================
// 2. HARDWARE PINS & OBJECTS
// ============================================================================
const int PIN_BTN_E217  = 12;
const int PIN_BTN_E104  = 14;
const int PIN_BTN_CLEAR = 27;
const int PIN_LED_FAULT = 26;
const int PIN_LED_OK    = 25;

PubSubClient mqtt(netClient);
LiquidCrystal_I2C lcd(0x27, 16, 2);

String activeFault = "";
unsigned long lastHeartbeat = 0;

void updateLcd(const String& line1, const String& line2) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1.substring(0, 16));
  lcd.setCursor(0, 1);
  lcd.print(line2.substring(0, 16));
}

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

  Serial.print("[WOKWI WS-01] Published -> fixpoint/line1/ws01/fault : ");
  Serial.println(payload);

  if (hasFault) {
    updateLcd("WS-01 FAULT!!", "Code: " + code);
  } else {
    updateLcd("WS-01 SMT-P1", "Status: NORMAL");
  }
}

void ensureMqtt() {
  while (!mqtt.connected()) {
    String clientId = "wokwi-esp32-ws01-" + String((uint32_t)esp_random() % 10000);
    const char* lwtTopic = "fixpoint/line1/ws01/status";
    const char* lwtMsg   = "{\"ws\":\"WS-01\",\"state\":\"offline\",\"lwt\":true}";

    Serial.print("[WOKWI WS-01] Connecting MQTT -> ");
    Serial.println(MQTT_HOST);
    updateLcd("WS-01 SMT-P1", "Connecting MQTT");

    bool ok;
    if (strlen(MQTT_USER) > 0) {
      ok = mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS, lwtTopic, 1, true, lwtMsg);
    } else {
      ok = mqtt.connect(clientId.c_str(), lwtTopic, 1, true, lwtMsg);
    }

    if (ok) {
      Serial.println("[WOKWI WS-01] MQTT Connected! LWT armed.");
      mqtt.publish(lwtTopic, "{\"ws\":\"WS-01\",\"state\":\"online\"}", true);
      digitalWrite(PIN_LED_OK, HIGH);
      if (activeFault.length() > 0) {
        updateLcd("WS-01 FAULT!!", "Code: " + activeFault);
      } else {
        updateLcd("WS-01 SMT-P1", "MQTT ONLINE");
      }
    } else {
      Serial.print("[WOKWI WS-01] MQTT failed rc=");
      Serial.println(mqtt.state());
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

  Wire.begin(21, 22);
  lcd.init();
  lcd.backlight();
  updateLcd("FixPoint WS-01", "WiFi Connecting");

  Serial.print("[WOKWI WS-01] Connecting to WiFi: ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect(true);
  delay(100);
  WiFi.begin(WIFI_SSID, WIFI_PASS, 6);

  int tries = 0;
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
    tries++;
    if (tries == 24) {
      // Fallback: full channel scan if channel 6 didn't associate
      Serial.print(" [retry scan, status=");
      Serial.print(WiFi.status());
      Serial.println("]");
      WiFi.disconnect(true);
      delay(100);
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    } else if (tries % 24 == 0) {
      Serial.print(" [status=");
      Serial.print(WiFi.status());
      Serial.println("]");
    }
  }
  Serial.print("\n[WOKWI WS-01] WiFi connected! IP: ");
  Serial.println(WiFi.localIP());

#if USE_TLS
  // Wokwi virtual ESP32 TLS connection to HiveMQ Cloud (port 8883)
  netClient.setInsecure();
#endif

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setKeepAlive(10); // Fast LWT detection (~15 s) if Wokwi stops abruptly
}

void loop() {
  ensureMqtt();
  mqtt.loop();

  if (digitalRead(PIN_BTN_E217) == LOW) {
    publishFault("E-217");
    delay(400);
  } else if (digitalRead(PIN_BTN_E104) == LOW) {
    publishFault("E-104");
    delay(400);
  } else if (digitalRead(PIN_BTN_CLEAR) == LOW) {
    publishFault("");
    delay(400);
  }

  unsigned long now = millis();
  if (now - lastHeartbeat >= 5000) {
    lastHeartbeat = now;
    String hb = "{\"ws\":\"WS-01\",\"state\":\"" + String(activeFault.length() ? "stopped" : "running") + "\"}";
    mqtt.publish("fixpoint/line1/ws01/heartbeat", hb.c_str(), false);
    Serial.println("[WOKWI WS-01] Heartbeat sent (5 s)");
  }
}
