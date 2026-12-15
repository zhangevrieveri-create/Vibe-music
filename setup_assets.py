"""
One-Click Sound Engine & Real Instrument SoundFont Downloader for Maple Cello Studio.
Downloads official open-source FluidSynth 2.6.4 (Windows x64) + real sampled SF2 SoundFonts:
  - lite   (~33 MB, ~10 sec): FluidSynth 2.6.4 + GeneralUser-GS.sf2 (261 instruments, ready to play all 9 tracks!)
  - studio (~1.4 GB):         Adds 1.2GB Salamander Yamaha C5 Concert Grand Piano + 206MB MuseScore_General.sf2
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SF_DIR = ROOT / "soundfonts"
FLUID_DIR = SF_DIR / "fluidsynth"
FLUID_DLL = FLUID_DIR / "fluidsynth-v2.6.4-win10-x64-cpp11" / "bin" / "libfluidsynth-3.dll"

URLS = {
    "fluidsynth": "https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip",
    "gm_lite": "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2",
    "musescore": "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf2",
    "salamander": "https://freepats.zenvoid.org/Piano/SalamanderGrandPiano/SalamanderGrandPiano-SF2-V3+20200602.tar.xz",
}


def _download(url: str, dst: Path, label: str):
    dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[下载中] {label} -> {dst.name}", flush=True)
    if shutil.which("curl"):
        subprocess.run(["curl", "-L", "--fail", "--retry", "3", "-o", str(dst), url], check=True)
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(dst, "wb") as f:
            shutil.copyfileobj(r, f)
    print(f"[完成] {dst.name} ({dst.stat().st_size / 1048576:.1f} MB)", flush=True)


def install_lite():
    SF_DIR.mkdir(parents=True, exist_ok=True)
    if not FLUID_DLL.exists():
        zpath = SF_DIR / "fluidsynth.zip"
        _download(URLS["fluidsynth"], zpath, "FluidSynth 2.6.4 音频引擎 (2.6 MB)")
        with zipfile.ZipFile(zpath, "r") as zf:
            zf.extractall(FLUID_DIR)
        zpath.unlink(missing_ok=True)
    else:
        print("[跳过] FluidSynth 2.6.4 已就绪。")

    gm_dst = SF_DIR / "GeneralUser-GS.sf2"
    if not gm_dst.exists() or gm_dst.stat().st_size < 25_000_000:
        _download(URLS["gm_lite"], gm_dst, "GeneralUser-GS 261种真实乐器基础库 (30.8 MB)")
    else:
        print("[跳过] GeneralUser-GS.sf2 已就绪。")


def install_studio():
    install_lite()
    ms_dst = SF_DIR / "MuseScore_General.sf2"
    if not ms_dst.exists() or ms_dst.stat().st_size < 215_000_000:
        _download(URLS["musescore"], ms_dst, "MuseScore_General 交响大提琴与管弦乐库 (206 MB)")
    else:
        print("[跳过] MuseScore_General.sf2 已就绪。")

    sal_sf2 = SF_DIR / "SalamanderGrandPiano-SF2-V3+20200602" / "SalamanderGrandPiano-V3+20200602.sf2"
    if not sal_sf2.exists():
        txz = SF_DIR / "SalamanderGrandPiano.tar.xz"
        _download(URLS["salamander"], txz, "Salamander 雅马哈 C5 音乐会三角钢琴 (296 MB 压缩包 -> 1.2 GB)")
        print("[解压中] 正在解压雅马哈 C5 三角钢琴音色库...", flush=True)
        subprocess.run(["tar", "-xf", str(txz), "-C", str(SF_DIR)], check=True)
        txz.unlink(missing_ok=True)
    else:
        print("[跳过] Salamander 雅马哈 C5 三角钢琴已就绪。")


def main():
    ap = argparse.ArgumentParser(description="Maple Cello Studio 自动音色库安装器")
    ap.add_argument(
        "--tier",
        choices=["lite", "studio"],
        default="",
        help="lite = 33MB 极速体验版; studio = 1.4GB 雅马哈C5+交响旗舰版",
    )
    args = ap.parse_args()
    tier = args.tier
    if not tier:
        print("======================================================")
        print("  Maple Cello Studio · 真实采样音色库一键安装器")
        print("======================================================")
        print("  1) lite   — 极速体验版 (~33 MB，约 10 秒，全部 9 轨直接可玩)")
        print("  2) studio — 旗舰录音棚版 (~1.4 GB，含 1.2GB 雅马哈C5三角钢琴 + 206MB 交响大提琴)")
        choice = input("请选择 [1/2，默认 1]: ").strip()
        tier = "studio" if choice in ("2", "studio", "s") else "lite"

    if tier == "studio":
        install_studio()
    else:
        install_lite()
    print("\n✅ 全部音色准备就绪！运行 `python chord_studio/server.py` 即可开始创作。")


if __name__ == "__main__":
    main()
