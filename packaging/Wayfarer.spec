# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the published Wayfarer.exe.

One file, no console. The commander downloads a single executable from the releases
page and runs it: no Python, no pip, no dependencies to install.

Build with:  python packaging/build.py
"""

from pathlib import Path

# SPECPATH is injected by PyInstaller; it points at this directory.
ROOT = Path(SPECPATH).resolve().parent  # noqa: F821

# Qt ships far more than this application touches, and every module left in costs
# download size. Anything the app imports, or that the Qt speech backend loads at
# runtime, has to stay - the rest is dead weight.
EXCLUDED_QT = [
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtGraphs",
    "PySide6.QtHelp",
    "PySide6.QtLocation",
    "PySide6.QtNfc",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtUiTools",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
]

# Big things the standard library drags in that a route assistant never uses.
EXCLUDED_STDLIB = [
    "tkinter",
    "unittest",
    "pydoc_data",
    "lib2to3",
    "test",
]

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "wayfarer_launch.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    # QtTextToSpeech is reached through a deferred import inside the voice engine, so
    # nothing in the source tree tells the analysis it is needed.
    hiddenimports=["PySide6.QtTextToSpeech"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_QT + EXCLUDED_STDLIB,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Wayfarer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # No console: the tool sits in the tray behind a full-screen game, and a terminal
    # window flashing up on every launch would be part of the game's alt-tab list.
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "packaging" / "wayfarer.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)
