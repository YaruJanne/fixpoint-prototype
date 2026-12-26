# FixPoint — Super Simple Team Guide (No Tech Skills Needed!)

Hi team! This is a simple, jargon-free guide so anyone can open, test, and understand our **FixPoint** prototype in under 3 minutes.

---

## 1. How to Open FixPoint

### Option A — Someone Else Already Started It (Easiest!)
1. Just click the **link** sent in the WhatsApp group (for example `https://....trycloudflare.com/hub` or `http://192.168.x.x:8080/hub`).
2. You do **not** need to install anything — it opens directly in Chrome, Safari, or Edge on your phone or laptop.

### Option B — Starting It on Your Own Windows Laptop
1. Open the **`fixpoint-prototype`** folder.
2. Double-click **`start_fixpoint.bat`** (a black window will pop up — **leave it open**, do not close it!).
3. Your browser will open automatically to the **FixPoint Home Hub**.
4. *(Optional)* Want to share it with teammates who are not on the same Wi-Fi? Double-click **`share_https.bat`** and copy the `https://...` link into WhatsApp.

---

## 2. What Each Tab Means (In Plain English)

When you open the Home Hub, you will see 5 main pages. Here is what each one represents:

| Page | What It Pretends To Be | When To Use It |
|---|---|---|
| **Home Hub** (`/hub`) | Welcome screen & menu | Start here — shows all links & live status |
| **3D Factory Twin** (`/3d`) | A 3D cartoon view of our factory | Best for **presentations & demo video** — click **Play 5-Scene Guided Demo** to watch it run automatically! |
| **Simulator Control** (`/simulator`) | The **3 Factory Machines** (Control Room) | Use this to "break" a machine, move the worker, or turn off Wi-Fi |
| **Technician App** (`/`) | The **Worker's Smartphone** | Use this to see the repair video, step-by-step cards, and log the fix |
| **Baseline PDF** (`/baseline`) | The **Old Way** (searching messy PDF manuals) | Used during our usability test to compare "Old Way vs. FixPoint" |
| **QR Sheet** (`/qr-sheet`) | Printable machine stickers | Scan with phone camera (or click QR buttons) to confirm which machine you are at |

---

## 3. How to Try a Full Repair (4 Easy Steps)

Open **Simulator Control** on one tab (or laptop) and **Technician App** on a second tab (or your phone):

1. **Step 1 — Break a Machine (`Simulator Control`):**
   Click the red **Fault E-217** button under **WS-01**. The WS-01 box turns red.
2. **Step 2 — Walk the Worker to the Machine (`Simulator Control`):**
   Click the **WS-01** box on the floor map (or click blue **Walk → WS-01**). A blue badge says *"Technician Here"*.
3. **Step 3 — Follow the Repair Guide (`Technician App`):**
   - Look at the phone screen — it automatically knows you are at **WS-01** and shows **Fault E-217**.
   - Tap **Confirm & Show Fix** → watch the short repair clip.
   - Tap **Go to Step Cards** → click **Next Step** until the end.
   - On Screen 4, tap **Done — Log Repair Version**. (This saves a record of which guide version was used.)
4. **Step 4 — Reset the Machine (`Simulator Control`):**
   Go back to **Simulator Control** and click the green **Clear** button under **WS-01**.
   > **Why doesn't the phone reset the machine automatically?**
   > For **factory safety** (just like our Assignment 1 proposal)! A worker's phone should never remotely restart a heavy machine over Wi-Fi. The worker presses Reset on the machine itself once the jam is physically cleared.

---

## 4. What Do the Other Test Buttons Do?

If you want to show off our smart features to the lecturer:

- **Trigger BLE Ambiguity:** Pretends the worker is standing right between two machines, so the phone isn't 100% sure which one → Phone asks to scan the machine's **QR code** (`FP-WS01`).
- **Simulate Edge Wi-Fi OFF:** Pretends the factory Wi-Fi cut out → The phone shows an orange **"Offline"** banner, **still plays the repair guide**, and saves the repair log to upload later when Wi-Fi comes back!
- **Loud Factory Noise (on Technician App):** Slide the **Test dBA** bar past **80 dBA** and wait 5 seconds (or turn on your real mic and clap/make noise) → The phone **mutes voice audio** and locks **English + Bahasa Melayu captions ON** so workers can read in a noisy factory.
- **Kill WS-01 Socket (Trigger LWT):** Pretends the machine's sensor died/unplugged → Within ~1 second, WS-01 turns orange and warns the worker to double-check the machine manually.
- **Inject SHA-256 Tamper:** Pretends a repair video was corrupted or hacked → The phone catches it, **blocks the bad video**, and switches safely to verified text step cards.

---

## 5. Got Lost or Clicked Too Many Buttons?

No worries! You cannot break anything.
- On **Simulator Control**, click the green **"↺ Got Lost? Reset Everything to Normal"** button at the top.
- On **3D Factory Twin**, click **"↺ Reset Normal"**.
Everything goes straight back to green!
