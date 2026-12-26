# FixPoint — Context-Aware Offline Maintenance Instruction Delivery

**Course:** MITM 5423 Pervasive Media Computing (Assignment 2 Prototype)  
**Faculty:** Fakulti Teknologi Maklumat & Komunikasi (FTMK), Universiti Teknikal Malaysia Melaka (UTeM)  
**Team:**
- Muhammad Syafiq bin Khairuddin (`M032610011`) — Team Leader & Technical Lead (Prototype Engineering, Evaluation, Report & Video Production)
- Nur Shahirah Abdul Aziz (`M032520021`) — Presentation Slides & Demo Narration (Part 2: BLE & Rule R1)
- Nur Syaza Ariqa binti Md Sulaiman (`M032520022`) — Presentation Slides & Demo Narration (Part 4: Safety Rules & Baseline)
- Naim Baihaqi bin Khairul Azman (`M032520023`) — Presentation Slides & Demo Narration (Part 3: QR Fallback & Offline PWA)

---

## 1. Architecture & Scope Alignment
Per lecturer feedback on Assignment 1 (documented in Appendix C), physical ESP32 hardware is not required and workstation fault/BLE telemetry is simulated over real **MQTT 3.1.1 (QoS 1, retained, auth, ACLs, Last Will)** while retaining **two real smartphone sensors**:
1. **Real Smartphone Camera** — workstation QR label confirmation (`FP-WS01`, `FP-WS02`, `FP-WS03`).
2. **Real Smartphone Microphone (Web Audio API)** — local on-device ambient noise metering (dBA scalar only; zero audio recorded) driving Rule R4 (>80 dBA for 5 s → captions/mute/vibration; <70 dBA for 10 s → restore audio).

All five adaptation rules (**R1–R5**), the **7-entity context model**, **SHA-256 clip integrity verification**, **Service Worker offline cache**, **WCAG 2.2 Level AA UI**, and **SQLite audit logging** run end-to-end.

---

## 2. Quick Setup & Run (Reproducible in < 60 Seconds)

### Prerequisites
- Python **3.10+** (tested on Python 3.12)
- One package: `paho-mqtt`

### Install & Configure
```powershell
pip install -r requirements.txt
copy .env.example .env
```
*(Edit `.env` to set your own local MQTT passwords. Never commit `.env` or `esp32_reference/secrets.h`.)*

### Launch the Complete System
```powershell
python run_fixpoint.py --demo
```
*(On Windows, you can also double-click **`start_fixpoint.bat`** for standalone local mode, or **`start_wokwi_mode.bat`** to connect with our live Wokwi ESP32 `WS-01` at `https://wokwi.com/projects/484094781718724609` and MQTTX Web.)*

Open these URLs in your browser:
- **Home Hub (All Modules):** `http://localhost:8000/hub`
- **3D Factory Twin & Live Data Flow:** `http://localhost:8000/3d`
- **Technician Smartphone PWA:** `http://localhost:8000/` *(or `http://<your-LAN-IP>:8000/` on phones over the same Wi-Fi/hotspot)*
- **Interactive Factory & Cloud Simulator:** `http://localhost:8000/simulator`
- **Credible Simpler Baseline (10 PDF Manuals + Timer):** `http://localhost:8000/baseline`
- **Printable Workstation QR Sheet:** `http://localhost:8000/qr-sheet`

### Share Remotely With Teammates / Phone Testers (Public HTTPS)
While `python run_fixpoint.py --demo` is running, double-click **`share_https.bat`** (uses Cloudflare Tunnel or built-in Windows OpenSSH via `localhost.run`) to get a free public `https://...` URL—allowing teammates and remote participants to open the PWA on Android/iPhone with full Camera QR and Microphone dBA support!

---

## 3. Optional Native Mosquitto, Node-RED & ESP32 Reference
- **Native Mosquitto:** Config and ACLs are included in `edge/mosquitto/mosquitto.conf` and `acl.conf`. Run `python run_fixpoint.py --external-broker` to connect to Mosquitto instead of the embedded Python MQTT broker.
- **Node-RED:** Import `edge/node_red/flows.json` directly into Node-RED to inspect or run Rules R1–R2 visually.
- **ESP32 Hardware Reference:** See `esp32_reference/ws01_fault_node.ino`, `secrets.h.example`, and `wiring_diagram.txt`.
- **Drop-In Filmed MP4 Clips:** Place real filmed clips named `E-217_v3.mp4`, `E-104_v2.mp4`, or `E-305_v1.mp4` into `media/clips/` and re-run `python media/generate_media.py`—the PWA automatically verifies their SHA-256 hash and switches to native `<video>` playback.

---

## 4. Running Automated Evaluation Benchmarks (Assignment 2 Section 6)
```powershell
# Runs >= 40 real trials per condition (C1/C2/C3), 50 superseded-cache checks,
# 10 real MQTT LWT socket-kill tests, 10 SHA-256 tamper tests, and 60 held-out Confusion Matrix trials:
python evaluation/run_benchmark.py --trials 40

# Analyse real human participant usability CSV (SUS mean±SD, median/p95, Wilcoxon signed-rank):
python evaluation/analyze_usability.py evaluation/usability_participants.csv
```
Sample dataset schema is provided in `evaluation/sample_data.csv` and blank logging sheet in `evaluation/usability_template.csv`.
