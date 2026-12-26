# How to Demonstrate FixPoint Using Wokwi + MQTT Web App + FixPoint Together

This guide shows you step-by-step how to connect **three live screens side-by-side** for your Assignment 2 live presentation and 5–7 minute demo video — **with zero physical hardware needed**:

1. **Wokwi (`wokwi.com`)** → Simulated **ESP32 Workstation `WS-01`** with 3 pushbuttons, 2 LEDs, and a 16×2 Machine HMI LCD.
2. **MQTTX Web (`mqttx.app/web-client`)** or **HiveMQ Web Client** → Live **MQTT Packet Display** showing real JSON faults, 5 s heartbeats, BLE RSSI, and Last Will (LWT) packets in real time.
3. **FixPoint (`FixPoint.exe` or `run_fixpoint.py`)** → Your **Context Engine (Rules R1–R5)**, **3D Factory Twin (`/3d`)**, and **Technician Smartphone PWA (`/`)**.

---

## Step 1 — Create Your Free Authenticated Cloud MQTT Broker (3 Minutes)

Using **HiveMQ Cloud Free** (recommended for Assignment 2 because it enforces **username/password authentication + TLS**, matching Table 1's security requirement):

1. Go to [https://www.hivemq.com/mqtt-cloud-broker/](https://www.hivemq.com/mqtt-cloud-broker/) and sign up for the **Free Serverless** tier (no credit card needed).
2. Click **Create Cluster** → copy your **Cluster URL** (looks like `abc12345.s1.eu.hivemq.cloud`).
3. Open **Access Management** → add a credential (e.g., Username: `fixpoint_demo`, Password: `YourStrongPassword123`).
4. Note the two ports:
   - **TLS TCP Port `8883`** → used by **Wokwi ESP32** and **FixPoint**.
   - **WebSocket TLS Port `8884`** (path `/mqtt`) → used by **MQTTX Web** in your browser.

*(Quick classroom alternative with zero signup: set `USE_TLS 0` in `wokwi/sketch.ino` and `FIXPOINT_MQTT_HOST=broker.emqx.io`, `FIXPOINT_MQTT_PORT=1883`, `FIXPOINT_MQTT_TLS=false` — great for fast practice, though use HiveMQ Cloud with auth for your final graded demo!)*

---

## Step 2 — Set Up Wokwi Virtual ESP32 (`WS-01`) (2 Minutes)

1. Go to [https://wokwi.com/projects/new/esp32](https://wokwi.com/projects/new/esp32).
2. Copy-paste the 3 ready-made files from your `wokwi/` folder into the matching Wokwi tabs:
   - **`sketch.ino`** ← paste `wokwi/sketch.ino` (replace `YOUR-CLUSTER...`, `YOUR_HIVEMQ_USERNAME`, `YOUR_HIVEMQ_PASSWORD` with your Step 1 values).
   - **`diagram.json`** ← paste `wokwi/diagram.json` (your ESP32, 16×2 LCD, 3 color-coded buttons, and 2 LEDs appear automatically!).
   - **Library Manager tab (`libraries.txt`)** ← add `PubSubClient` and `LiquidCrystal I2C` (from `wokwi/libraries.txt`).
3. Click the green **▶ Play** button in Wokwi!
   - Watch the LCD change to **`MQTT ONLINE`** and the **Green ONLINE LED** turn on!

---

## Step 3 — Open MQTT Web App for Live Telemetry Display (1 Minute)

1. Open [https://mqttx.app/web-client](https://mqttx.app/web-client) in a browser tab.
2. Click **+ New Connection**:
   - **Name:** `FixPoint Line 1 Monitor`
   - **Host:** `wss://` + your HiveMQ Cluster URL (e.g. `abc12345.s1.eu.hivemq.cloud`)
   - **Port:** `8884` | **Path:** `/mqtt`
   - **Username / Password:** your HiveMQ credentials
   - Click **Connect**.
3. Click **+ New Subscription** → Topic: **`fixpoint/line1/#`** → QoS `1` → **Confirm**.
4. You will immediately see WS-01's 5-second heartbeats appearing live!

---

## Step 4 — Connect Your Existing FixPoint Software (1 Minute)

1. In your `fixpoint-prototype/` folder, copy `.env.example` to **`.env`** and edit:
   ```ini
   FIXPOINT_MQTT_HOST=abc12345.s1.eu.hivemq.cloud
   FIXPOINT_MQTT_PORT=8883
   FIXPOINT_MQTT_TLS=true
   FIXPOINT_EXTERNAL_WS01=true
   FIXPOINT_MQTT_USER=fixpoint_demo
   FIXPOINT_MQTT_PASS=YourStrongPassword123
   FIXPOINT_SIM_USER=fixpoint_demo
   FIXPOINT_SIM_PASS=YourStrongPassword123
   ```
   *(Never commit `.env` to GitHub/ZIP — `.gitignore` already protects it!)*
2. Start FixPoint:
   - **Using Python:** `python run_fixpoint.py --external-broker --wokwi-ws01`
   - **Or using `FixPoint.exe`:** Just keep `.env` in the same folder as `FixPoint.exe` and double-click `FixPoint.exe`!
3. Open **3D Factory Twin** (`http://localhost:8000/3d`) on your PC and **Technician Phone App** (`http://localhost:8000/` or via **Share Public HTTPS Link** on a real smartphone).

---

## Step 5 — Live 4-Minute Demonstration Script (What to Show the Lecturer!)

Arrange your screen with **Wokwi (top-left)**, **MQTTX Web (bottom-left)**, **FixPoint 3D Twin (top-right)**, and **Technician PWA on phone/tab (bottom-right)**:

1. **Scene 1 — Live Hardware-to-Phone Fault Flow (~60 s):**
   - Press the **Red `Fault E-217` pushbutton** on the Wokwi ESP32 breadboard.
   - **Point out all 4 reactions simultaneously:**
     1. Wokwi **Red LED lights up** & LCD shows `WS-01 FAULT!! Code: E-217`.
     2. **MQTTX Web** displays the live retained JSON packet on `fixpoint/line1/ws01/fault`.
     3. **FixPoint 3D Twin** flashes WS-01 red and launches an animated MQTT packet to the Edge and HTTP clip packet to the Technician.
     4. **Technician PWA** pops up *"You are at WS-01 — Fault E-217 detected"* → tap **Confirm & Show Fix** → verified SHA-256 clip + EN/BM captions play → step through cards → tap **Done — Log Repair Version** (SQLite audit row appears!).
   - Press the **Green `Clear / Reset` pushbutton** on Wokwi → Red LED turns off, LCD returns to `Status: NORMAL`, and 3D Twin + PWA turn green!

2. **Scene 2 — Real Physical Smartphone Sensors (~45 s):**
   - On `/simulator`, click **Trigger BLE Ambiguity (<3 dB → Force QR)** → scan the printed **`FP-WS01`** QR code with your real phone camera → location locks at confidence `1.0`.
   - Enable **Live Mic (dBA)** on the phone and make loud noise (`>80 dBA` for 5 s) → audio auto-mutes and bilingual EN+BM captions lock ON (Rule R4).

3. **Scene 3 — Real Failure Tests (~60 s):**
   - **Real MQTT Last Will (Rule R2):** Trigger `Fault E-217` in Wokwi, then click Wokwi's red **■ Stop** button (simulating sudden power/USB loss!). Within ~15 s, **MQTTX Web** shows the broker's LWT `{"ws":"WS-01","state":"offline","lwt":true}`, the 3D Twin turns WS-01 amber, and the PWA displays the **Stale Sensor Warning**!
   - **Offline Cache (Rule R3):** Click **Simulate Edge Wi-Fi OFF** → PWA still plays verified cached clip (`0 B` network) with amber banner and queues audit logs locally.
   - **Tamper Protection (Rule R5):** Click **Inject SHA-256 Tamper** → PWA blocks corrupted clip immediately and degrades to verified text step cards.

4. **Scene 4 — Results Summary (~45 s):**
   - Switch to your presentation slide showing your measured metrics (`348.92 ms` median online, `<1 ms` offline, `99.87%` bandwidth saved vs. PDF, `60/60` held-out confusion matrix, `100%` pass on R2/R3/R5 failure tests, plus your human SUS results).
