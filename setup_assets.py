"""
One-Click Sound Engine & Real Instrument SoundFont Downloader for Maple Cello Studio.
Supports automatic breakpoint resume (-C -), multi-mirror fallback (GitHub + China-friendly mirrors),
and file-size validation:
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
FLUID_NESTED = FLUID_DIR / "fluidsynth-v2.6.4-win10-x64-cpp11"

URLS: dict[str, list[str]] = {
    "fluidsynth": [
        "https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip",
        "https://ghfast.top/https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip",
        "https://gh-proxy.com/https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip",
    ],
    "gm_lite": [
        "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2",
        "https://ghfast.top/https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2",
        "https://gh-proxy.com/https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2",
    ],
    "musescore": [
        "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf2",
    ],
    "salamander": [
        "https://freepats.zenvoid.org/Piano/SalamanderGrandPiano/SalamanderGrandPiano-SF2-V3+20200602.tar.xz",
    ],
}


def _find_fluid_dll() -> Path | None:
    for cand in (
        FLUID_NESTED / "bin" / "libfluidsynth-3.dll",
        FLUID_DIR / "bin" / "libfluidsynth-3.dll",
    ):
        if cand.exists():
            return cand
    if FLUID_DIR.exists():
        for p in FLUID_DIR.rglob("libfluidsynth-3.dll"):
            return p
    return None


def _download_with_mirrors(urls: list[str], dst: Path, label: str, min_bytes: int = 100_000):
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + ".part")
    curl_bin = shutil.which("curl.exe") or shutil.which("curl")
    last_err = ""

    for idx, url in enumerate(urls, start=1):
        print(f"[下载中 {idx}/{len(urls)}] {label} -> {dst.name}", flush=True)
        print(f"    源地址: {url}", flush=True)
        try:
            if curl_bin:
                cmd = [
                    curl_bin, "-L", "--fail",
                    "-C", "-",
                    "--retry", "5",
                    "--retry-delay", "2",
                    "--retry-all-errors",
                    "--connect-timeout", "15",
                    "--speed-time", "20",
                    "--speed-limit", "1024",
                    "-o", str(part),
                    url,
                ]
                res = subprocess.run(cmd)
                if res.returncode != 0:
                    raise RuntimeError(f"curl exited with code {res.returncode}")
            else:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
                    shutil.copyfileobj(r, f)

            if part.exists() and part.stat().st_size >= min_bytes:
                if dst.exists():
                    dst.unlink()
                part.rename(dst)
                print(f"[完成] {dst.name} ({dst.stat().st_size / 1048576:.1f} MB)", flush=True)
                return
            raise RuntimeError(f"Downloaded file too small ({part.stat().st_size if part.exists() else 0} bytes)")
        except Exception as e:
            last_err = str(e)
            print(f"[提示] 当前镜像下载受阻 ({e})，自动切换下一个镜像并续传...", flush=True)
            # If the partial file is tiny/HTML error page, clear it before trying next mirror
            if part.exists() and part.stat().st_size < 65536:
                part.unlink(missing_ok=True)

    raise RuntimeError(f"所有镜像均下载失败 ({dst.name}): {last_err}")


def install_lite():
    SF_DIR.mkdir(parents=True, exist_ok=True)
    if not _find_fluid_dll():
        zpath = SF_DIR / "fluidsynth.zip"
        _download_with_mirrors(URLS["fluidsynth"], zpath, "FluidSynth 2.6.4 音频引擎 (2.6 MB)", min_bytes=1_000_000)
        with zipfile.ZipFile(zpath, "r") as zf:
            names = zf.namelist()
            has_root_dir = any(n.startswith("fluidsynth-") for n in names)
            target_dir = FLUID_DIR if has_root_dir else FLUID_NESTED
            target_dir.mkdir(parents=True, exist_ok=True)
            zf.extractall(target_dir)
        zpath.unlink(missing_ok=True)
        dll = _find_fluid_dll()
        if not dll:
            raise RuntimeError("FluidSynth 解压后未找到 libfluidsynth-3.dll")
        print(f"[就绪] FluidSynth 引擎路径: {dll}", flush=True)
    else:
        print("[跳过] FluidSynth 2.6.4 已就绪。", flush=True)

    gm_dst = SF_DIR / "GeneralUser-GS.sf2"
    if not gm_dst.exists() or gm_dst.stat().st_size < 25_000_000:
        _download_with_mirrors(
            URLS["gm_lite"], gm_dst, "GeneralUser-GS 261种真实乐器基础库 (30.8 MB)", min_bytes=25_000_000
        )
    else:
        print("[跳过] GeneralUser-GS.sf2 已就绪。", flush=True)


def install_studio():
    install_lite()
    ms_dst = SF_DIR / "MuseScore_General.sf2"
    if not ms_dst.exists() or ms_dst.stat().st_size < 215_000_000:
        _download_with_mirrors(
            URLS["musescore"], ms_dst, "MuseScore_General 交响大提琴与管弦乐库 (206 MB)", min_bytes=210_000_000
        )
    else:
        print("[跳过] MuseScore_General.sf2 已就绪。", flush=True)

    sal_sf2 = SF_DIR / "SalamanderGrandPiano-SF2-V3+20200602" / "SalamanderGrandPiano-V3+20200602.sf2"
    if not sal_sf2.exists():
        txz = SF_DIR / "SalamanderGrandPiano.tar.xz"
        _download_with_mirrors(
            URLS["salamander"], txz, "Salamander 雅马哈 C5 音乐会三角钢琴 (296 MB 压缩包 -> 1.2 GB)", min_bytes=250_000_000
        )
        print("[解压中] 正在解压雅马哈 C5 三角钢琴音色库...", flush=True)
        subprocess.run(["tar", "-xf", str(txz), "-C", str(SF_DIR)], check=True)
        txz.unlink(missing_ok=True)
    else:
        print("[跳过] Salamander 雅马哈 C5 三角钢琴已就绪。", flush=True)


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
    print("\n✅ 全部音色准备就绪！运行 `python chord_studio/server.py --open` 即可开始创作。")


if __name__ == "__main__":
    main()
