# -*- mode: python ; coding: utf-8 -*-
# 学迹 StudyTrace · PyInstaller build (one-folder / portable)
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("assets/studytrace.ico", "assets"),
        ("README.md", "."),
        ("PRIVACY.md", "."),
    ],
    hiddenimports=[
        "PySide6.QtNetwork",
        "PySide6.QtPrintSupport",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebChannel",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQuick3D",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtDesigner",
        "PySide6.QtSql",
        "PySide6.QtTest",
        "PySide6.QtBluetooth",
        "PySide6.QtNfc",
        "PySide6.QtPositioning",
        "PySide6.QtSerialPort",
        "PySide6.QtWebSockets",
        "numpy", "cv2", "matplotlib", "scipy", "sklearn", "pandas",
        "tkinter", "httpx", "pytest", "IPython",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
# Qt on Windows must use Schannel. PyInstaller otherwise picks the first
# libssl and libcrypto found on PATH, which can come from different vendors.
# Keep the non-x64-suffixed CPython _ssl and _hashlib dependencies.
from pathlib import Path
qt_openssl = {"qopensslbackend.dll", "libssl-3-x64.dll", "libcrypto-3-x64.dll"}
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in qt_openssl]
if not any(Path(entry[0]).name.lower() == "qschannelbackend.dll" for entry in a.binaries):
    raise RuntimeError("Windows Qt Schannel plugin missing")

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="学迹",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/studytrace.ico",
    version="version_info.txt",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="学迹",
)
