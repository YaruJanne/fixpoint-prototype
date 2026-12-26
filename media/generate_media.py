"""
FixPoint Media Asset & SHA-256 Manifest Generator
Generates:
  - 3 approved SMT repair instruction packages (E-217, E-104, E-305)
    with WebVTT captions, step cards (progressive disclosure), and playable
    timed visual clip bundles (or auto-hashes real .mp4 clips placed in media/clips/).
  - Realistic multi-machine Baseline SOP manual repository for comparative testing.
  - Master manifest.json with genuine SHA-256 digests for Rule R5 verification.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from edge.paths import MEDIA_DIR

CLIPS_DIR = MEDIA_DIR / "clips"
BASELINE_DIR = MEDIA_DIR / "baseline_docs"


CLIPS_SPEC = [
    {
        "clip_id": "CLIP-E217",
        "fault_code": "E-217",
        "machine_model": "SMT-P1",
        "title": "Nozzle Pickup Vacuum Error Recovery",
        "version": 3,
        "superseded_versions": [1, 2],
        "approver": "Ir. Ahmad Faizal (Process Engineering)",
        "approved_at": "2026-12-10 09:30:00",
        "duration_sec": 25,
        "steps": [
            {
                "step": 1,
                "start_sec": 0,
                "end_sec": 5,
                "short": "Verify machine is in SAFE PAUSE and interlock door is latched.",
                "short_bm": "Pastikan mesin dalam mod SAFE PAUSE dan pintu keselamatan berkunci.",
                "details": "Confirm green SAFE LED on SMT-P1 front bezel. Pressure gauge must read 0.0 MPa before opening head cover.",
                "visual_tag": "SAFETY LOCK",
                "accent": "#0B5ED7",
            },
            {
                "step": 2,
                "start_sec": 5,
                "end_sec": 10,
                "short": "Release Head #2 pickup nozzle collar counter-clockwise.",
                "short_bm": "Longgarkan kolar muncung Head #2 mengikut arah lawan jam.",
                "details": "Part ID: NZ-402B Ceramic Tip. Grip only the knurled ring—never touch the ceramic vacuum orifice with bare fingers.",
                "visual_tag": "REMOVE NOZZLE",
                "accent": "#0B5ED7",
            },
            {
                "step": 3,
                "start_sec": 10,
                "end_sec": 15,
                "short": "Inspect rubber vacuum tip and clear blocked solder debris with IPA swab.",
                "short_bm": "Periksa hujung vakum getah dan bersihkan sisa dengan swab IPA.",
                "details": "Use 99% Isopropyl Alcohol lint-free swab. Replace nozzle immediately if tip cracks exceed 0.2 mm.",
                "visual_tag": "CLEAN & INSPECT",
                "accent": "#0B5ED7",
            },
            {
                "step": 4,
                "start_sec": 15,
                "end_sec": 20,
                "short": "Reseat nozzle until audible click and run Vacuum Self-Test.",
                "short_bm": "Pasang semula muncung sehingga berbunyi klik dan jalankan Ujian Vakum.",
                "details": "Target vacuum check: -78 kPa to -85 kPa. Torque limit: hand-tight (0.4 N·m max).",
                "visual_tag": "VACUUM TEST",
                "accent": "#137333",
            },
            {
                "step": 5,
                "start_sec": 20,
                "end_sec": 25,
                "short": "Close interlock cover, press RESET on WS-01, and log completion.",
                "short_bm": "Tutup pintu keselamatan, tekan RESET di WS-01, dan rekod selesai.",
                "details": "Verify fault code E-217 clears and first 3 test placements pass AOI alignment.",
                "visual_tag": "RESET & VERIFY",
                "accent": "#137333",
            },
        ],
    },
    {
        "clip_id": "CLIP-E104",
        "fault_code": "E-104",
        "machine_model": "SMT-F2",
        "title": "Component Tape Feeder Jam Clearance",
        "version": 2,
        "superseded_versions": [1],
        "approver": "Ir. Ahmad Faizal (Process Engineering)",
        "approved_at": "2026-12-12 14:15:00",
        "duration_sec": 20,
        "steps": [
            {
                "step": 1,
                "start_sec": 0,
                "end_sec": 5,
                "short": "Unlatch Feeder Bay #4 lever and slide cassette clear of rail.",
                "short_bm": "Buka tuil Bay #4 dan tarik kaset keluar dari rel.",
                "details": "Feeder Model: CL-8mm Electric. Check yellow bay LED is solid before pulling cassette.",
                "visual_tag": "UNLOCK BAY",
                "accent": "#0B5ED7",
            },
            {
                "step": 2,
                "start_sec": 5,
                "end_sec": 10,
                "short": "Lift cover-tape tension arm and remove twisted 8 mm carrier tape.",
                "short_bm": "Angkat lengan ketegangan pita dan keluarkan pita pembawa 8 mm yang tersekat.",
                "details": "Trim damaged sprocket holes cleanly with ESD-safe scissors. Discard loose 0402 resistors in ESD bin.",
                "visual_tag": "CLEAR JAM",
                "accent": "#0B5ED7",
            },
            {
                "step": 3,
                "start_sec": 10,
                "end_sec": 15,
                "short": "Align sprocket pins, snap tape shutter closed, and feed 2 pitches.",
                "short_bm": "Selaraskan pin gegancu, tutup penutup pita, dan maju 2 langkah.",
                "details": "Ensure cover tape peels smoothly at 165° angle without slack.",
                "visual_tag": "RE-INDEX TAPE",
                "accent": "#137333",
            },
            {
                "step": 4,
                "start_sec": 15,
                "end_sec": 20,
                "short": "Lock cassette back in Bay #4, clear E-104, and resume line.",
                "short_bm": "Kunci semula kaset di Bay #4, padam E-104, dan sambung operasi.",
                "details": "Confirm Bay #4 status turns green and feeder pitch counter synchronises.",
                "visual_tag": "RESUME BAY",
                "accent": "#137333",
            },
        ],
    },
    {
        "clip_id": "CLIP-E305",
        "fault_code": "E-305",
        "machine_model": "AOI-R3",
        "title": "Reflow Conveyor Optical Sensor Reset",
        "version": 1,
        "superseded_versions": [],
        "approver": "Pn. Liyana Roslan (QA Lead)",
        "approved_at": "2026-12-14 11:00:00",
        "duration_sec": 20,
        "steps": [
            {
                "step": 1,
                "start_sec": 0,
                "end_sec": 5,
                "short": "Verify PCB exit zone is clear and conveyor temperature is safe.",
                "short_bm": "Pastikan zon keluar PCB kosong dan suhu konveyor selamat.",
                "details": "Wear heat-resistant ESD gloves if exit hood exceeds 50 °C.",
                "visual_tag": "CHECK EXIT ZONE",
                "accent": "#0B5ED7",
            },
            {
                "step": 2,
                "start_sec": 5,
                "end_sec": 10,
                "short": "Wipe flux residue from exit photo-sensor lens S-09.",
                "short_bm": "Lap sisa fluks pada kanta penderia optik S-09.",
                "details": "Sensor part: Omron EE-SX670. Use dry microfiber optical wipe—never abrasive cloth.",
                "visual_tag": "CLEAN SENSOR S-09",
                "accent": "#0B5ED7",
            },
            {
                "step": 3,
                "start_sec": 10,
                "end_sec": 15,
                "short": "Hold AOI-R3 sensor calibration button for 3 seconds until blue flash.",
                "short_bm": "Tekan butang kalibrasi AOI-R3 selama 3 saat sehingga lampu biru berkelip.",
                "details": "Confirm baseline reflectance indicator reads 92%–100% on controller.",
                "visual_tag": "CALIBRATE S-09",
                "accent": "#137333",
            },
            {
                "step": 4,
                "start_sec": 15,
                "end_sec": 20,
                "short": "Pass dummy verification board, confirm clear trigger, and tap Done.",
                "short_bm": "Lalukan papan ujian, sahkan pengesanan lancar, dan tekan Selesai.",
                "details": "Fault E-305 must stay cleared for 10 consecutive seconds before full speed resume.",
                "visual_tag": "VERIFY BOARD",
                "accent": "#137333",
            },
        ],
    },
]


def _fmt_vtt_ts(sec: int) -> str:
    m = sec // 60
    s = sec % 60
    return f"00:{m:02d}:{s:02d}.000"


def _build_vtt(clip: dict) -> str:
    lines = ["WEBVTT", ""]
    for st in clip["steps"]:
        lines.append(f"{st['step']}")
        lines.append(f"{_fmt_vtt_ts(st['start_sec'])} --> {_fmt_vtt_ts(st['end_sec'])}")
        lines.append(f"Step {st['step']}: {st['short']}")
        lines.append(f"[BM] {st['short_bm']}")
        lines.append("")
    return "\n".join(lines)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_all() -> dict:
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_clips = {}

    for spec in CLIPS_SPEC:
        base_name = f"{spec['fault_code']}_v{spec['version']}"
        vtt_path = CLIPS_DIR / f"{base_name}.vtt"
        vtt_path.write_text(_build_vtt(spec), encoding="utf-8")

        # If team placed a real filmed .mp4 clip, prefer it automatically!
        real_mp4 = CLIPS_DIR / f"{base_name}.mp4"
        clip_bundle_path = CLIPS_DIR / f"{base_name}.fpclip.json"

        # Always write the timed animated instruction bundle (works 100% out of the box!)
        bundle_payload = {
            "format": "fixpoint-animated-clip-v1",
            "clip_id": spec["clip_id"],
            "fault_code": spec["fault_code"],
            "machine_model": spec["machine_model"],
            "title": spec["title"],
            "version": spec["version"],
            "duration_sec": spec["duration_sec"],
            "steps": spec["steps"],
        }
        clip_bundle_path.write_text(json.dumps(bundle_payload, indent=2), encoding="utf-8")

        if real_mp4.exists():
            media_file = real_mp4
            media_type = "video/mp4"
        else:
            media_file = clip_bundle_path
            media_type = "application/fixpoint-clip+json"

        sha = _sha256_file(media_file)
        size_bytes = media_file.stat().st_size

        manifest_clips[spec["clip_id"]] = {
            "clip_id": spec["clip_id"],
            "fault_code": spec["fault_code"],
            "machine_model": spec["machine_model"],
            "title": spec["title"],
            "version": spec["version"],
            "superseded_versions": spec["superseded_versions"],
            "approver": spec["approver"],
            "approved_at": spec["approved_at"],
            "duration_sec": spec["duration_sec"],
            "media_url": f"/media/clips/{media_file.name}",
            "media_type": media_type,
            "vtt_url": f"/media/clips/{vtt_path.name}",
            "sha256": sha,
            "size_bytes": size_bytes,
            "steps": spec["steps"],
        }

    manifest = {
        "master_version": 3,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "clips": manifest_clips,
        "generic_fallback": {
            "clip_id": "GENERIC-SAFE",
            "fault_code": "UNMAPPED",
            "machine_model": "ALL-SMT",
            "title": "Generic Safe Stop & Supervisor Escalation",
            "version": 1,
            "superseded_versions": [],
            "approver": "Plant Safety Committee",
            "approved_at": "2026-12-01 08:00:00",
            "duration_sec": 15,
            "media_url": None,
            "media_type": "steps-only",
            "vtt_url": None,
            "sha256": "",
            "size_bytes": 0,
            "steps": [
                {"step": 1, "short": "Do not bypass machine safety interlocks.", "short_bm": "Jangan pintas kunci keselamatan mesin.", "details": "Keep station in SAFE PAUSE."},
                {"step": 2, "short": "Record exact fault code displayed on machine HMI.", "short_bm": "Catat kod kerosakan tepat pada skrin HMI.", "details": "Take note of station ID and error message."},
                {"step": 3, "short": "Tap 'Call Supervisor' to obtain approved procedure.", "short_bm": "Tekan 'Panggil Penyelia' untuk prosedur diluluskan.", "details": "Supervisor extension: Ext. 4401."},
            ],
        },
    }

    manifest_path = MEDIA_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Build realistic multi-document Baseline Shared-Drive SOP Pack (12 folders/manuals)
    baseline_docs = [
        {"doc_id": "SOP-SMT-01", "machine": "SMT-P1", "category": "Pick-and-Place", "revision": "Rev 2 (OLD — 2025)", "size_kb": 4280, "faults": ["E-201", "E-209", "E-217"], "summary": "Legacy SMT-P1 maintenance binder (warning: contains older E-217 v2 steps)."},
        {"doc_id": "SOP-SMT-02", "machine": "SMT-P1", "category": "Pick-and-Place", "revision": "Rev 3 (Approved Dec 2026)", "size_kb": 4620, "faults": ["E-210", "E-214", "E-217", "E-220"], "summary": "Current SMT-P1 Nozzle & Vacuum Maintenance Manual.", "steps": CLIPS_SPEC[0]["steps"]},
        {"doc_id": "SOP-SMT-03", "machine": "SMT-P1", "category": "Calibration", "revision": "Rev 1 (2024)", "size_kb": 3120, "faults": ["E-230", "E-231"], "summary": "SMT-P1 Gantry Axis Homing and Vision Calibration."},
        {"doc_id": "SOP-F2-01", "machine": "SMT-F2", "category": "Feeder Systems", "revision": "Rev 1 (OLD — 2025)", "size_kb": 3890, "faults": ["E-101", "E-104"], "summary": "Archived Feeder Jam guide (superseded by Rev 2)."},
        {"doc_id": "SOP-F2-02", "machine": "SMT-F2", "category": "Feeder Systems", "revision": "Rev 2 (Approved Dec 2026)", "size_kb": 4150, "faults": ["E-102", "E-104", "E-109"], "summary": "Current SMT-F2 Electric Tape Feeder Jam & Indexing Manual.", "steps": CLIPS_SPEC[1]["steps"]},
        {"doc_id": "SOP-F2-03", "machine": "SMT-F2", "category": "Solder Printer", "revision": "Rev 4 (2026)", "size_kb": 5210, "faults": ["E-112", "E-118"], "summary": "Stencil Alignment & Squeegee Pressure Adjustment Manual."},
        {"doc_id": "SOP-AOI-01", "machine": "AOI-R3", "category": "Reflow Oven", "revision": "Rev 2 (2025)", "size_kb": 4900, "faults": ["E-301", "E-302"], "summary": "Reflow Thermal Zone Profile & Blower Fault Recovery."},
        {"doc_id": "SOP-AOI-02", "machine": "AOI-R3", "category": "Optical Inspection", "revision": "Rev 1 (Approved Dec 2026)", "size_kb": 3740, "faults": ["E-304", "E-305", "E-308"], "summary": "Current AOI-R3 Conveyor & Optical Sensor Reset Manual.", "steps": CLIPS_SPEC[2]["steps"]},
        {"doc_id": "SOP-GEN-01", "machine": "ALL-SMT", "category": "Plant Safety", "revision": "Rev 5 (2026)", "size_kb": 2840, "faults": ["LOTO", "E-900"], "summary": "General SMT Plant ESD, Interlock, and Emergency Stop Manual."},
        {"doc_id": "SOP-GEN-02", "machine": "ALL-SMT", "category": "Preventive", "revision": "Rev 3 (2026)", "size_kb": 3360, "faults": ["PM-01", "PM-02"], "summary": "Weekly Preventive Maintenance & Lubrication Checklist."},
    ]
    (BASELINE_DIR / "manuals.json").write_text(json.dumps(baseline_docs, indent=2), encoding="utf-8")

    # Generate real, viewable, downloadable PDF 1.4 files for all 10 baseline manuals
    for doc in baseline_docs:
        _write_baseline_pdf(doc, BASELINE_DIR / f"{doc['doc_id']}.pdf")

    # Generate scannable ISO/IEC 18004 QR SVGs for all 3 workstations
    from media.qr_gen import write_qr_svg
    for qr_code in ("FP-WS01", "FP-WS02", "FP-WS03"):
        write_qr_svg(qr_code, CLIPS_DIR / f"qr_{qr_code}.svg")

    print(f"Generated manifest ({len(manifest_clips)} clips), 3 QR SVGs, and baseline pack ({len(baseline_docs)} real PDFs).")
    return manifest


def _pdf_escape(text: str) -> str:
    clean = text.replace("\u2014", "-").replace("\u2013", "-").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    safe = clean.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_pdf_lines(text: str, max_chars: int = 84) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) > max_chars and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines or [""]


def _write_baseline_pdf(doc: dict, out_path: Path) -> None:
    """Write a clean, valid PDF 1.4 SOP manual (pure Python, zero external dependencies)."""
    ops = [
        "0.08 0.16 0.34 rg",
        "0 760 612 82 re f",
        "1 1 1 rg",
        "BT /F2 16 Tf 42 806 Td (" + _pdf_escape(f"{doc['doc_id']}.pdf — {doc['machine']} ({doc['category']})") + ") Tj ET",
        "BT /F1 10 Tf 42 782 Td (" + _pdf_escape(f"PLANT-NAS Shared Drive Baseline Manual | Revision: {doc['revision']} | Faults: {', '.join(doc['faults'])}") + ") Tj ET",
        "0 0 0 rg",
    ]
    y = 730
    if "OLD" in doc.get("revision", ""):
        ops.extend([
            "0.99 0.91 0.91 rg",
            "42 706 528 28 re f",
            "0.72 0.11 0.11 rg",
            "BT /F2 10 Tf 50 716 Td (BASELINE NOTE: This archived PDF is OUTDATED. Shared drives do not block superseded manuals.) Tj ET",
            "0 0 0 rg",
        ])
        y = 682

    ops.append(f"BT /F2 12 Tf 42 {y} Td (1. Scope and Summary) Tj ET")
    y -= 18
    for ln in _wrap_pdf_lines(doc.get("summary", ""), 86):
        ops.append(f"BT /F1 10 Tf 42 {y} Td ({_pdf_escape(ln)}) Tj ET")
        y -= 14

    y -= 10
    ops.append(f"BT /F2 12 Tf 42 {y} Td (2. Standard Maintenance Procedure) Tj ET")
    y -= 20

    steps = doc.get("steps") or [
        {
            "step": 1,
            "short": "Verify machine is halted and lockout/tagout (LOTO) interlock is engaged.",
            "details": "Consult full OEM maintenance binder Section 14.3 before servicing internal assemblies.",
        },
        {
            "step": 2,
            "short": doc.get("summary", "Inspect affected module and clear mechanical or optical obstruction."),
            "details": f"Covered fault codes: {', '.join(doc.get('faults', []))}.",
        },
        {
            "step": 3,
            "short": "Verify subsystem sensor readings and run single-board test cycle before production resume.",
            "details": "Record manual completion on shift paper logbook (no automatic digital version traceability).",
        },
    ]

    for st in steps:
        if y < 90:
            break
        ops.append(f"BT /F2 10.5 Tf 42 {y} Td ({_pdf_escape('Step ' + str(st['step']) + ': ' + st['short'])}) Tj ET")
        y -= 15
        if st.get("short_bm"):
            for ln in _wrap_pdf_lines("[BM] " + st["short_bm"], 84):
                ops.append(f"BT /F1 9.5 Tf 54 {y} Td ({_pdf_escape(ln)}) Tj ET")
                y -= 13
        if st.get("details"):
            for ln in _wrap_pdf_lines(st["details"], 84):
                ops.append(f"BT /F1 9.5 Tf 54 {y} Td ({_pdf_escape(ln)}) Tj ET")
                y -= 13
        y -= 8

    ops.extend([
        "0.4 0.45 0.52 rg",
        "BT /F1 8.5 Tf 42 42 Td (MITM 5423 Pervasive Media Computing - FixPoint Credible Simpler Baseline PDF Artefact | UTeM) Tj ET",
    ])

    stream_bytes = ("\n".join(ops) + "\n").encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"endstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    out_path.write_bytes(bytes(pdf))


if __name__ == "__main__":
    generate_all()
