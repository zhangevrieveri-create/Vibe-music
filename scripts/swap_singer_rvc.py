"""
Universal RVC Voice-Swap & IE800S Studio Mix Helper for Music Studio.
Supports:
  - Legacy HiFi-GAN + contentvec models (e.g. LiJian_v1)
  - New Colab RefineGAN (32kHz) + chinese-hubert-base models
    (e.g. LinJunJie_Clean_RefineGAN, ZhouJieLun_Clean_RefineGAN, LiJian_Clean_RefineGAN)
Applies clean pre-RVC filtering, zero-buzz RVC inference, IE800S warm chest-voice mastering,
dark-silk concert-hall reverb, and lossless 44.1kHz 16-bit WAV mixdown.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, r"D:\ComfyUI\output\rain_clear_lamp_song")
import master_lijian_ie800s as mj

APPLIO_DIR = Path(r"D:\ComfyUI\output\tools\Applio")
APPLIO_PY = APPLIO_DIR / ".venv" / "Scripts" / "python.exe"


def run_rvc_generic(
    in_wav: Path,
    out_wav: Path,
    pth_path: Path,
    index_path: Path,
    embedder: str = "contentvec",
    pitch: int = 0,
    index_rate: float = 0.48,
    protect: float = 0.42,
    volume_envelope: float = 0.18,
    f0_method: str = "rmvpe",
    formant_shift: bool = True,
    formant_qfrency: float = 1.5,
    formant_timbre: float = 0.94,
):
    env = os.environ.copy()
    env["MPLBACKEND"] = "Agg"
    env["KMP_DUPLICATE_LIB_OK"] = "TRUE"
    env["OMP_NUM_THREADS"] = "4"
    cmd = [
        str(APPLIO_PY),
        "core.py",
        "infer",
        "--input-path", str(in_wav),
        "--output-path", str(out_wav),
        "--pth-path", str(pth_path),
        "--index-path", str(index_path),
        "--pitch", str(pitch),
        "--index-rate", str(index_rate),
        "--volume-envelope", str(volume_envelope),
        "--protect", str(protect),
        "--f0-method", f0_method,
        "--embedder-model", embedder,
    ]
    if formant_shift:
        cmd += [
            "--formant-shifting",
            "--formant-qfrency", str(formant_qfrency),
            "--formant-timbre", str(formant_timbre),
        ]
    print(f"[RVC] {in_wav.name} | model={pth_path.name} | embedder={embedder} | f0={f0_method} | idx={index_rate}", flush=True)
    last_rc = -1
    for attempt in range(1, 4):
        res = subprocess.run(cmd, cwd=str(APPLIO_DIR), env=env)
        last_rc = res.returncode
        if res.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 100_000:
            return
        print(f"[WARN] RVC attempt {attempt}/3 failed (rc={res.returncode}), retrying...", flush=True)
    raise RuntimeError(f"RVC inference failed after 3 attempts (last rc={last_rc}) for {in_wav}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--vocal", required=True, help="Clean dry lead vocal WAV (from BS-Roformer or OpenUTAU)")
    p.add_argument("--inst", required=True, help="Clean accompaniment WAV")
    p.add_argument("--pth", required=True, help="RVC .pth model path")
    p.add_argument("--index", required=True, help="RVC .index path")
    p.add_argument("--out-mix", required=True, help="Output mixed 44.1k 16-bit WAV")
    p.add_argument("--out-vocal", default="", help="Optional path to save mastered converted vocal stem")
    p.add_argument("--embedder", default="auto", choices=["auto", "contentvec", "chinese-hubert-base"])
    p.add_argument("--pitch", type=int, default=0)
    p.add_argument("--index-rate", type=float, default=0.50)
    p.add_argument("--protect", type=float, default=0.42)
    p.add_argument("--volume-envelope", type=float, default=0.18)
    p.add_argument("--f0-method", default="rmvpe")
    p.add_argument("--no-formant", action="store_true")
    p.add_argument("--formant-timbre", type=float, default=0.94)
    p.add_argument("--vocal-gain-db", type=float, default=0.8)
    p.add_argument("--reverb-wet", type=float, default=0.16)
    p.add_argument("--reverb-rt60", type=float, default=1.95)
    args = p.parse_args()

    voc_p = Path(args.vocal)
    inst_p = Path(args.inst)
    pth_p = Path(args.pth)
    idx_p = Path(args.index)
    out_mix = Path(args.out_mix)

    embedder = args.embedder
    if embedder == "auto":
        embedder = "chinese-hubert-base" if "refinegan" in pth_p.name.lower() or "clean" in pth_p.name.lower() else "contentvec"

    tmp_dir = out_mix.parent / "_tmp_swap"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    guide_wav = tmp_dir / "guide_in.wav"
    raw_rvc_wav = tmp_dir / "rvc_out.wav"

    voc_in = mj.load_stereo_44k(voc_p)
    inst_in = mj.load_stereo_44k(inst_p)
    mj.save_wav16(mj.clean_guide_vocal_for_rvc(voc_in), guide_wav)

    run_rvc_generic(
        guide_wav, raw_rvc_wav, pth_p, idx_p,
        embedder=embedder, pitch=args.pitch, index_rate=args.index_rate,
        protect=args.protect, volume_envelope=args.volume_envelope,
        f0_method=args.f0_method, formant_shift=(not args.no_formant),
        formant_timbre=args.formant_timbre,
    )

    voc_m = mj.master_vocal_ie800s(mj.load_stereo_44k(raw_rvc_wav))
    if args.out_vocal:
        mj.save_wav16(voc_m, Path(args.out_vocal))

    voc_wet = mj.add_dark_silk_hall_reverb(voc_m, sr=44100, wet=args.reverb_wet, rt60=args.reverb_rt60, predelay_ms=28.0)
    inst_pol = mj.polish_instrumental_ie800s(inst_in)
    max_len = max(len(voc_wet), len(inst_pol))
    if len(voc_wet) < max_len:
        voc_wet = np.pad(voc_wet, ((0, max_len - len(voc_wet)), (0, 0)))
    if len(inst_pol) < max_len:
        inst_pol = np.pad(inst_pol, ((0, max_len - len(inst_pol)), (0, 0)))

    mix = voc_wet * (10.0 ** (args.vocal_gain_db / 20.0)) + inst_pol
    peak = float(np.max(np.abs(mix)))
    target = 10.0 ** (-0.5 / 20.0)
    if peak > target:
        mix = mix * (target / peak)
    mj.save_wav16(mix, out_mix)
    print(f"[MIX SAVED] {out_mix} ({out_mix.stat().st_size/1024/1024:.2f} MB | {len(mix)/44100:.1f}s)", flush=True)


if __name__ == "__main__":
    main()