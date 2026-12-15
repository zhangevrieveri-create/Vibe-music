"""
ACE-Step 1.5 Co-Production Runner (Workflow 1 Repaint & Workflow 2 Audio-to-Audio Cover).
Uses the local ComfyUI server (http://127.0.0.1:8188) and VAEDecodeAudioTiled (RTX 4090 VRAM-safe).
"""
import argparse
import shutil
import sys
import wave
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

sys.path.insert(0, r"D:\ComfyUI\output\ai_music_mv")
import run_music

COMFY_INPUT_DIR = Path(r"D:\ComfyUI\input")


def stage_audio_to_comfy_input(src: Path) -> str:
    COMFY_INPUT_DIR.mkdir(parents=True, exist_ok=True)
    dst_name = f"studio_{src.name}"
    shutil.copy2(src, COMFY_INPUT_DIR / dst_name)
    return dst_name


def save_lossless_wav(src_audio: Path, dst_wav: Path, target_db: float = -0.5):
    data, sr = sf.read(str(src_audio), dtype="float64", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    target_sr = 44100
    if sr != target_sr:
        g = gcd(sr, target_sr)
        data = np.stack([resample_poly(data[:, c], target_sr // g, sr // g) for c in range(2)], axis=1)
    peak = float(np.abs(data).max())
    target_amp = 10 ** (target_db / 20.0)
    if peak > target_amp:
        data = data * (target_amp / peak)
    pcm = np.round(np.clip(data, -1.0, 1.0) * 32767.0).astype(np.int16)
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(target_sr)
        wf.writeframes(pcm.tobytes())


def build_a2a_workflow(
    input_audio_name: str,
    tags: str,
    lyrics: str,
    duration: float,
    bpm: int,
    keyscale: str,
    seed: int,
    denoise: float,
    prefix: str,
) -> dict:
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
        "2": {
            "class_type": "TextEncodeAceStepAudio1.5",
            "inputs": {
                "clip": ["1", 1],
                "tags": tags,
                "lyrics": lyrics,
                "seed": seed,
                "bpm": bpm,
                "duration": duration,
                "timesignature": "4",
                "language": "zh",
                "keyscale": keyscale,
                "generate_audio_codes": False,
                "cfg_scale": 2.0,
                "temperature": 0.85,
                "top_p": 0.9,
                "top_k": 0,
                "min_p": 0.0,
            },
        },
        "3": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "10": {"class_type": "LoadAudio", "inputs": {"audio": input_audio_name}},
        "11": {"class_type": "VAEEncodeAudio", "inputs": {"audio": ["10", 0], "vae": ["1", 2]}},
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["4", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["11", 0],
                "seed": seed,
                "steps": 10,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": denoise,
            },
        },
        "7": {
            "class_type": "VAEDecodeAudioTiled",
            "inputs": {"samples": ["6", 0], "vae": ["1", 2], "tile_size": 1024, "overlap": 64},
        },
        "8": {"class_type": "SaveAudio", "inputs": {"audio": ["7", 0], "filename_prefix": prefix}},
    }


def splice_repaint(orig_wav: Path, repainted_wav: Path, out_wav: Path, start_sec: float, end_sec: float, fade_sec: float = 0.25):
    """Crossfade only [start_sec, end_sec] from repainted_wav into orig_wav cleanly."""
    a, sr = sf.read(str(orig_wav), dtype="float32", always_2d=True)
    b, sr_b = sf.read(str(repainted_wav), dtype="float32", always_2d=True)
    if sr_b != sr:
        g = gcd(sr_b, sr)
        b = np.stack([resample_poly(b[:, c], sr // g, sr_b // g) for c in range(b.shape[1])], axis=1).astype(np.float32)
    n = min(len(a), len(b))
    out = a[:n].copy()
    s0 = max(0, int(start_sec * sr))
    s1 = min(n, int(end_sec * sr))
    f = max(1, min(int(fade_sec * sr), (s1 - s0) // 3))
    mask = np.zeros(n, dtype=np.float32)
    mask[s0:s1] = 1.0
    mask[s0 : s0 + f] = np.linspace(0.0, 1.0, f, dtype=np.float32)
    mask[s1 - f : s1] = np.linspace(1.0, 0.0, f, dtype=np.float32)
    out = out * (1.0 - mask[:, None]) + b[:n] * mask[:, None]
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), np.clip(out, -0.99, 0.99), sr, subtype="PCM_16")


def main():
    p = argparse.ArgumentParser(description="ACE-Step 1.5 Audio-to-Audio / Repaint Co-Production Tool")
    p.add_argument("--mode", choices=["a2a", "repaint"], required=True)
    p.add_argument("--ref-audio", required=True, help="Skeleton/humming WAV (a2a) or existing song WAV (repaint)")
    p.add_argument("--tags", required=True)
    p.add_argument("--lyrics-file", required=True)
    p.add_argument("--bpm", type=int, default=64)
    p.add_argument("--keyscale", default="A major")
    p.add_argument("--seed", type=int, default=20260001)
    p.add_argument("--denoise", type=float, default=0.65, help="0.45=closer to melody skeleton, 0.75=richer re-orchestration")
    p.add_argument("--start-sec", type=float, default=0.0, help="Repaint start second")
    p.add_argument("--end-sec", type=float, default=0.0, help="Repaint end second")
    p.add_argument("--out-wav", required=True)
    args = p.parse_args()

    ref = Path(args.ref_audio)
    info = sf.info(str(ref))
    lyrics = Path(args.lyrics_file).read_text(encoding="utf-8").strip()
    staged_name = stage_audio_to_comfy_input(ref)
    prefix = f"music_studio/{Path(args.out_wav).stem}_raw"

    run_music.free_vram()
    wf = build_a2a_workflow(
        input_audio_name=staged_name,
        tags=args.tags,
        lyrics=lyrics,
        duration=round(info.duration, 2),
        bpm=args.bpm,
        keyscale=args.keyscale,
        seed=args.seed,
        denoise=args.denoise,
        prefix=prefix,
    )
    entry = run_music.run_prompt(wf, f"studio-{args.mode}")
    raw_out = run_music.extract_audio_path(entry)
    run_music.free_vram()

    out_path = Path(args.out_wav)
    if args.mode == "repaint" and args.end_sec > args.start_sec:
        tmp_full = out_path.with_name(out_path.stem + "_full_repaint.wav")
        save_lossless_wav(raw_out, tmp_full)
        splice_repaint(ref, tmp_full, out_path, args.start_sec, args.end_sec)
        print(f"[REPAINT DONE] Spliced [{args.start_sec:.1f}s - {args.end_sec:.1f}s] -> {out_path}")
    else:
        save_lossless_wav(raw_out, out_path)
        print(f"[A2A DONE] {out_path}")


if __name__ == "__main__":
    main()
