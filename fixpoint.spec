# -*- mode: python ; coding: utf-8 -*-
# PyInstaller specification for building standalone FixPoint.exe (zero Python required)

a = Analysis(
    ['desktop_app.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('pwa', 'pwa'),
        ('.env.example', '.'),
        ('assets/fixpoint.ico', 'assets'),
    ],
    hiddenimports=[
        'paho.mqtt.client',
        'paho.mqtt.enums',
        'media.qr_gen',
        'run_fixpoint',
        'sqlite3',
        'asyncio',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'pandas', 'scipy', 'PIL'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='FixPoint',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon='assets/fixpoint.ico',
)
