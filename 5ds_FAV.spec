# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path
import re
project_root = Path(SPECPATH).resolve()
# The exe name follows favorite_app/__init__.py so the updater can match release assets.
version = re.search(r'__version__ = "([0-9.]+)"',
                    (project_root / 'favorite_app/__init__.py').read_text(encoding='utf-8')).group(1)

a = Analysis(
    [str(project_root / 'main_gui.pyw')],
    pathex=[],
    binaries=[],
    datas=[(str(project_root / 'favorite_app/alert.wav'), '.'), (str(project_root / 'favorite_app/favlist.csv'), '.'), (str(project_root / 'favorite_app/imagefile.csv'), '.'), (str(project_root / 'favorite_app/images'), 'images'), (str(project_root / 'favorite_app/app.png'), '.'), (str(project_root / 'favorite_app/app.ico'), '.')],
    hiddenimports=[],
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
    name=f'5ds_FAV_{version}',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(project_root / 'favorite_app/app.ico')],
)
