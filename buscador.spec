# -*- mode: python ; coding: utf-8 -*-
"""Empaqueta la aplicacion en un solo ejecutable con PyInstaller.

Uso (desde la raiz del proyecto):
    python -m pip install "pyinstaller>=6"
    python -m PyInstaller --noconfirm buscador.spec

El resultado queda en dist/: BuscadorDePuestos.exe en Windows o
BuscadorDePuestos en Linux/macOS. Se incluyen config.example.json y los
catalogos de idioma como datos porque se leen en tiempo de ejecucion.
"""

a = Analysis(
    ["buscador/app.py"],
    pathex=["buscador"],
    binaries=[],
    datas=[
        ("buscador/config.example.json", "."),
        ("buscador/idioma/es.json", "idioma"),
        ("buscador/idioma/en.json", "idioma"),
        ("EULA.txt", "."),
        ("THIRD_PARTY_NOTICES.txt", "."),
        ("LICENSE", "."),
    ],
    hiddenimports=["verificar", "pypdf"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="BuscadorDePuestos",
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
)
