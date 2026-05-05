# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path


project_dir = Path.cwd()
ffmpeg_bin = project_dir / "ffmpeg" / "bin"
ytdlp_exe = project_dir / "tools" / "yt-dlp.exe"

ffmpeg_binaries = []
if ffmpeg_bin.exists():
    for path in ffmpeg_bin.glob("*"):
        if path.suffix.lower() in {".exe", ".dll"}:
            ffmpeg_binaries.append((str(path), "ffmpeg/bin"))

tool_binaries = []
if ytdlp_exe.exists():
    tool_binaries.append((str(ytdlp_exe), "tools"))


a = Analysis(
    ["YoutubeSave.py"],
    pathex=[str(project_dir)],
    binaries=ffmpeg_binaries + tool_binaries,
    datas=[],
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
    name="YouTube_ダウンローダー_v2.0",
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
)
