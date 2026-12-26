# Deploying & Sharing FixPoint (Zero Local Python Setup!)

You have **two easy ways** to share FixPoint with teammates, usability testers, or your lecturer without asking them to install Python or run terminal commands.

---

## Option 1 — Standalone Windows App (`dist/FixPoint.exe`)

Everything (Python 3.12, MQTT 3.1.1 broker, Context Engine, Virtual Workstations, 3D Factory Twin, Technician PWA, Baseline PDF, and Desktop Launcher UI) is compiled into **one single file**:

- File location: `dist/FixPoint.exe`

### How Anyone Uses It on Any Windows Desktop
1. Send them `FixPoint.exe` (via OneDrive, Google Drive, USB, or zipped).
2. They double-click **`FixPoint.exe`** (if Windows SmartScreen shows *"Windows protected your PC"* because it's an unsigned student app, click **More info → Run anyway**).
3. The **FixPoint Desktop Launcher** window appears and automatically opens the **Home Hub** in their browser — zero installation, zero Python required!
4. To test on a phone on the same Wi-Fi, click **Copy Wi-Fi Share Link**. To share with someone over the internet (with real smartphone Camera QR + Mic dBA over HTTPS), click **Share Public HTTPS Link**.

### How to Rebuild `FixPoint.exe` After Future Edits
Double-click **`build_windows_exe.bat`** (or run `python -m PyInstaller fixpoint.spec --clean`).

---

## Option 2 — Permanent Free Cloud HTTPS Link (Render.com — Recommended for Phones & Lecturers!)

Deploying to **Render.com** gives you a **permanent `https://fixpoint-utem.onrender.com/hub` URL** that works on any laptop or smartphone worldwide — with **real HTTPS** enabled automatically so phone Camera QR scanning and Microphone dBA work out of the box!

### 3-Minute Setup Steps
1. Upload the `fixpoint-prototype` folder to a **GitHub** repository (make sure `.env`, `dist/`, `build/`, and `*.db` are ignored — `.gitignore` already protects them!).
2. Go to [https://render.com](https://render.com) and sign in with GitHub (Free tier — no credit card required).
3. Click **New + → Blueprint** (or **Web Service**), connect your GitHub repo — Render automatically reads **`render.yaml`**.
4. Click **Apply / Deploy** and wait ~2 minutes.
5. Share your live link:
   - Home Hub: `https://<your-app>.onrender.com/hub`
   - 3D Factory Twin: `https://<your-app>.onrender.com/3d`
   - Technician Phone App: `https://<your-app>.onrender.com/`
   - Simulator Control: `https://<your-app>.onrender.com/simulator`
   - Baseline PDF: `https://<your-app>.onrender.com/baseline`

*(Alternative: the included **`Dockerfile`** and **`railway.json`** also let you deploy with one click on Railway, Fly.io, or Google Cloud Run.)*
