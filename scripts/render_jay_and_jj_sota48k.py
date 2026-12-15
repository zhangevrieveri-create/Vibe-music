"""
One-click Jay Chou & JJ Lin Clean SOTA48k EMA Voice-Swap & Studio Mixdown
for 《不再喜欢你》 (V4 C-Minor Dark Cello Edition with Bridge & Final Chorus).

Usage:
  python render_jay_and_jj_sota48k.py --vocal "<path_to_dry_vocal.wav>"
  (If --inst is omitted, automatically uses the latest exported pure accompaniment master!)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter

sys.path.insert(0, r"D:\ComfyUI\output\rain_clear_lamp_song")
import master_lijian_ie800s as mj  # noqa: E402

PROJ_DIR = Path(r"D:\ComfyUI\output\music_studio\projects\不再喜欢你_和弦原创\V3_暗夜大提琴版_原创工程")
APPLIO_DIR = Path(r"D:\ComfyUI\output\tools\Applio")
APPLIO_PY = APPLIO_DIR / ".venv" / "Scripts" / "python.exe"
FFMPEG_BIN = r"D:\ComfyUI\output\tools\bin"

MODELS = {
    "周杰伦_SOTA48k": {
        "pth": Path(r"D:\ComfyUI\output\AI_Singing_Models\ZhouJieLun_Clean_SOTA48k\ZhouJieLun_Clean_SOTA48k_BEST_EMA.pth"),
        "idx": Path(r"D:\ComfyUI\output\AI_Singing_Models\ZhouJieLun_Clean_SOTA48k\ZhouJieLun_Clean_SOTA48k.index"),
        "index_rate": 0.65,
        "protect": 0.35,
        "vocal_gain_db": 0.8,
    },
    "林俊杰_SOTA48k": {
        "pth": Path(r"D:\ComfyUI\output\AI_Singing_Models\LinJunJie_Clean_SOTA48k\LinJunJie_Clean_SOTA48k_BEST_EMA.pth"),
        "idx": Path(r"D:\ComfyUI\output\AI_Singing_Models\LinJunJie_Clean_SOTA48k\LinJunJie_Clean_SOTA48k.index"),
        "index_rate": 0.65,
        "protect": 0.35,
        "vocal_gain_db": 0.8,
    },
}


def run_rvc(in_wav: Path, out_wav: Path, pth: Path, idx: Path, pitch: int = 0, index_rate: float = 0.65, protect: float = 0.35):
    env = {
        **os.environ,
        "PATH": FFMPEG_BIN + os.pathsep + os.environ.get("PATH", ""),
        "MPLBACKEND": "Agg",
        "KMP_DUPLICATE_LIB_OK": "TRUE",
        "OMP_NUM_THREADS": "4",
    }
    cmd = [
        str(APPLIO_PY), "core.py", "infer",
        "--input-path", str(in_wav),
        "--output-path", str(out_wav),
        "--pth-path", str(pth),
        "--index-path", str(idx),
        "--pitch", str(pitch),
        "--index-rate", str(index_rate),
        "--volume-envelope", "0.18",
        "--protect", str(protect),
        "--f0-method", "rmvpe",
        "--embedder-model", "contentvec",
    ]
    print(f"[RVC] {in_wav.name} -> {out_wav.name}", flush=True)
    for attempt in range(1, 4):
        res = subprocess.run(cmd, cwd=str(APPLIO_DIR), env=env)
        if res.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 100_000:
            return
        print(f"[WARN] attempt {attempt}/3 rc={res.returncode}", flush=True)
    raise RuntimeError(f"RVC inference failed for {pth.name}")


def master_vocal_transparent(voc: np.ndarray, sr: int = 44100, target_rms_db: float = -14.6) -> np.ndarray:
    v = mj.apply_sos(voc, butter(2, 66.0, btype="high", fs=sr, output="sos"))
    v = mj.apply_sos(v, mj.biquad_peaking(200.0, +1.1, 0.85, sr))
    v = mj.apply_sos(v, mj.biquad_peaking(380.0, -1.0, 1.00, sr))
    v = mj.apply_sos(v, mj.biquad_peaking(3200.0, -0.6, 1.12, sr))
    v = mj.dynamic_de_fizz(v, sr=sr, lo_hz=6200.0, hi_hz=11600.0, max_cut_db=1.5)
    v = mj.apply_sos(v, butter(2, 16500.0, btype="low", fs=sr, output="sos"))
    v = mj.lowmid_analog_warmth(v, sr=sr, split_hz=950.0, drive=0.07)
    v = mj.gentle_opto_comp(v, sr=sr, ratio=1.9, thresh_db=-15.5)
    cur_rms = float(np.sqrt(np.mean(v ** 2)) + 1e-12)
    v = v * ((10.0 ** (target_rms_db / 20.0)) / cur_rms)
    pk = float(np.max(np.abs(v)))
    if pk > 0.89:
        v = v * (0.89 / pk)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vocal", required=True, help="Clean dry lead vocal WAV (from OpenUTAU or studio mic)")
    ap.add_argument("--inst", default="", help="Pure instrumental WAV (defaults to latest V3/V4 master)")
    ap.add_argument("--pitch", type=int, default=0, help="Pitch shift semitones (0 for male guide, -12 for female guide)")
    args = ap.parse_args()

    voc_path = Path(args.vocal)
    inst_path = Path(args.inst) if args.inst else (PROJ_DIR / "04_母带成品音频_Master" / "不再喜欢你_C小调_64BPM_纯伴奏母带.wav")
    out_dir = PROJ_DIR / "06_歌手成品_周杰伦与林俊杰SOTA48k"
    tmp_dir = out_dir / "_tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    voc_in = mj.load_stereo_44k(voc_path)
    inst_in = mj.load_stereo_44k(inst_path)
    guide_clean = tmp_dir / "guide_clean.wav"
    mj.save_wav16(mj.clean_guide_vocal_for_rvc(voc_in), guide_clean)

    for tag, cfg in MODELS.items():
        raw_out = tmp_dir / f"{tag}_raw.wav"
        run_rvc(guide_clean, raw_out, cfg["pth"], cfg["idx"], pitch=args.pitch, index_rate=cfg["index_rate"], protect=cfg["protect"])
        voc_m = master_vocal_transparent(mj.load_stereo_44k(raw_out))
        dry_path = out_dir / f"不再喜欢你_{tag}_纯净人声干声.wav"
        mj.save_wav16(voc_m, dry_path)

        voc_wet = mj.add_dark_silk_hall_reverb(voc_m, sr=44100, wet=0.16, rt60=1.95, predelay_ms=28.0)
        max_len = max(len(voc_wet), len(inst_in))
        if len(voc_wet) < max_len:
            voc_wet = np.pad(voc_wet, ((0, max_len - len(voc_wet)), (0, 0)))
        inst_pad = np.pad(inst_in, ((0, max_len - len(inst_in)), (0, 0))) if len(inst_in) < max_len else inst_in

        mix = voc_wet * (10.0 ** (cfg["vocal_gain_db"] / 20.0)) + inst_pad * 0.92
        pk = float(np.max(np.abs(mix)))
        if pk > 0.93:
            mix = mix * (0.93 / pk)
        mix_path = out_dir / f"不再喜欢你_{tag}_暗夜大提琴完整版.wav"
        mj.save_wav16(mix, mix_path)
        print(f"[DONE] {mix_path}", flush=True)


if __name__ == "__main__":
    main()
