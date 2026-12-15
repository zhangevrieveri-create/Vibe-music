"""
End-to-End Studio Singer Pipeline for 《不再喜欢你》 (User-Locked Mix + Bridge + Final Chorus):
  1. Ensure ComfyUI (127.0.0.1:8188) is up; run ACE-Step 1.5 A2A on user's locked C-Minor 64 BPM skeleton + full lyrics
  2. Shut down temporary ComfyUI to free GPU VRAM
  3. Run BS-Roformer (--skip-dereverb) to isolate the dry lead vocal & AI-expanded instrumental
  4. Run Jay Chou SOTA48k EMA & JJ Lin SOTA48k EMA RVC with transparent studio mastering
  5. Mix BOTH singers onto:
       (a) User's EXACT locked C-Minor Dark Cello + Rain instrumental master (100% authentic stems!)
       (b) Hybrid Studio Master (User's locked instrumental + subtle ACE-Step cohesion layer)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

PROJ_DIR = Path(r"D:\ComfyUI\output\music_studio\projects\不再喜欢你_和弦原创\V3_暗夜大提琴版_原创工程")
MASTER_DIR = PROJ_DIR / "04_母带成品音频_Master"
STEMS_DIR = PROJ_DIR / "03_独立分轨干声Stems_WAV"
OUT_DIR = PROJ_DIR / "06_歌手成品_周杰伦与林俊杰SOTA48k"
WORK_DIR = OUT_DIR / "_work"
for d in (OUT_DIR, WORK_DIR):
    d.mkdir(parents=True, exist_ok=True)

COMFY_DIR = Path(r"D:\ComfyUI")
COMFY_PY = COMFY_DIR / ".venv" / "Scripts" / "python.exe"
UVR_PY = Path(r"D:\GPT-SoVITS\.venv\Scripts\python.exe")
SEP_SCRIPT = Path(r"D:\ComfyUI\output\separated_vocals\run_separate.py")
COPROD_SCRIPT = Path(r"D:\ComfyUI\output\music_studio\acestep_co_produce.py")

SKEL_WAV = MASTER_DIR / "不再喜欢你_C小调_64BPM_完整编曲示范.wav"
USER_INST_WAV = MASTER_DIR / "不再喜欢你_C小调_64BPM_纯伴奏母带.wav"

sys.path.insert(0, str(PROJ_DIR))
import render_jay_and_jj_sota48k as rjj  # noqa: E402
sys.path.insert(0, r"D:\ComfyUI\output\rain_clear_lamp_song")
import master_lijian_ie800s as mj  # noqa: E402

LYRICS_TEXT = """[Intro]

[Verse]
不是直接划句号
总要对自己负责
最坏结果都想过
坦诚才无坚不摧
我把真心捧给你
换来廉价的试探
我的底线在那里
先跟自己和解

[Pre-Chorus]
以为遇到了对的人
却是编织好的陷阱
等思绪都理清
庆幸及时止损

[Chorus]
我不想再喜欢你了
跟心动的自己告别
这跌宕心情
至少没留任何遗憾
抱抱辛苦的自己
你真的已经很棒了
只是他配不上你的好

[Bridge]
你可别小瞧我了
反正还有时间
敢试探底线
就承担后果

[Chorus]
我不想再喜欢你了
抱抱辛苦的自己
你真的已经很棒了
只是他配不上你的好

[Outro]
"""


def comfy_is_up() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_comfyui():
    if comfy_is_up():
        print("[ComfyUI] Already running on 8188.", flush=True)
        return None
    print("[ComfyUI] Starting temporary ComfyUI server on 127.0.0.1:8188...", flush=True)
    log_out = open(WORK_DIR / "comfy_stdout.log", "w", encoding="utf-8")
    log_err = open(WORK_DIR / "comfy_stderr.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [str(COMFY_PY), "main.py", "--listen", "127.0.0.1", "--port", "8188"],
        cwd=str(COMFY_DIR),
        stdout=log_out,
        stderr=log_err,
    )
    t0 = time.time()
    while time.time() - t0 < 180:
        if comfy_is_up():
            print(f"[ComfyUI] Ready in {time.time()-t0:.1f}s!", flush=True)
            return proc
        if proc.poll() is not None:
            raise RuntimeError("ComfyUI exited unexpectedly during startup!")
        time.sleep(2)
    proc.terminate()
    raise RuntimeError("ComfyUI startup timed out")


def main():
    assert SKEL_WAV.exists() and USER_INST_WAV.exists(), "Locked WAVs missing!"
    lyrics_file = WORK_DIR / "lyrics_full.txt"
    lyrics_file.write_text(LYRICS_TEXT, encoding="utf-8")

    a2a_wav = WORK_DIR / "a2a_singing_guide_Cminor_64BPM.wav"
    if not a2a_wav.exists() or a2a_wav.stat().st_size < 500_000:
        comfy_proc = ensure_comfyui()
        try:
            print("[STEP 1] Running ACE-Step 1.5 A2A singing generation (C minor, 64 BPM)...", flush=True)
            tags = (
                "Mandopop cinematic dark ballad, Jay Chou and JJ Lin emotional style, C minor, 64 BPM, 4/4, "
                "warm expressive lyrical Chinese male tenor vocal singing all Mandarin lyrics clearly and emotionally "
                "in smooth legato following the exact melody, chord progression, and dramatic bridge climax, "
                "deep concert grand piano, smooth sustained solo cello, soft classical nylon guitar, "
                "subtle warm strings, soft rimshot ballad drums, gentle autumn rain ambience, clean studio master"
            )
            subprocess.run([
                str(COMFY_PY),
                str(COPROD_SCRIPT),
                "--mode", "a2a",
                "--ref-audio", str(SKEL_WAV),
                "--tags", tags,
                "--lyrics-file", str(lyrics_file),
                "--bpm", "64",
                "--keyscale", "C minor",
                "--seed", "20261215",
                "--denoise", "0.76",
                "--out-wav", str(a2a_wav),
            ], check=True)
        finally:
            if comfy_proc is not None:
                print("[ComfyUI] Stopping temporary server to free VRAM for BS-Roformer & RVC...", flush=True)
                comfy_proc.terminate()
                try:
                    comfy_proc.wait(timeout=15)
                except Exception:
                    comfy_proc.kill()
                time.sleep(2)

    # STEP 2: BS-Roformer vocal/instrumental separation
    staging = WORK_DIR / "staging"
    sep_dir = WORK_DIR / "separated"
    staging.mkdir(parents=True, exist_ok=True)
    for f in staging.iterdir():
        f.unlink()
    shutil.copy2(a2a_wav, staging / a2a_wav.name)

    print("[STEP 2] Running BS-Roformer vocal separation...", flush=True)
    subprocess.run(
        [str(UVR_PY), str(SEP_SCRIPT), "--input-dir", str(staging), "--out-dir", str(sep_dir), "--skip-dereverb"],
        check=True,
    )

    voc_cands = sorted((sep_dir / "01_bsroformer_vocals").glob("*.wav"))
    inst_cands = sorted((sep_dir / "02_instrumental").glob("*.wav"))
    assert voc_cands and inst_cands, "BS-Roformer failed to produce stems!"
    dry_guide_voc = voc_cands[0]
    a2a_inst_wav = inst_cands[0]

    # STEP 3: Jay Chou & JJ Lin SOTA48k EMA Voice-Swap + Studio Mixdowns!
    print("[STEP 3] Running Jay Chou & JJ Lin SOTA48k EMA RVC + Mastering...", flush=True)
    voc_in = mj.load_stereo_44k(dry_guide_voc)
    user_inst = mj.load_stereo_44k(USER_INST_WAV)
    a2a_inst = mj.load_stereo_44k(a2a_inst_wav)

    guide_clean = WORK_DIR / "guide_clean_for_rvc.wav"
    mj.save_wav16(mj.clean_guide_vocal_for_rvc(voc_in), guide_clean)

    # Align lengths
    n_len = max(len(voc_in), len(user_inst))
    def pad_to(arr: np.ndarray, n: int) -> np.ndarray:
        if len(arr) >= n:
            return arr[:n]
        return np.pad(arr, ((0, n - len(arr)), (0, 0)))

    user_inst_aligned = pad_to(user_inst, n_len)
    a2a_inst_aligned = pad_to(a2a_inst, n_len)
    # Hybrid instrumental: 68% User's exact locked dark-cello+rain stems + 32% ACE-Step studio cohesion
    hybrid_inst = user_inst_aligned * 0.72 + a2a_inst_aligned * 0.34
    h_pk = float(np.max(np.abs(hybrid_inst)))
    if h_pk > 0.88:
        hybrid_inst = hybrid_inst * (0.88 / h_pk)

    for tag, cfg in rjj.MODELS.items():
        raw_out = WORK_DIR / f"{tag}_raw.wav"
        rjj.run_rvc(guide_clean, raw_out, cfg["pth"], cfg["idx"], pitch=0, index_rate=cfg["index_rate"], protect=cfg["protect"])
        voc_m = rjj.master_vocal_transparent(mj.load_stereo_44k(raw_out))

        # Save clean dry vocal stem both in 06_歌手成品 and 03_独立分轨干声Stems_WAV!
        dry_out = OUT_DIR / f"不再喜欢你_{tag}_纯净人声干声.wav"
        mj.save_wav16(voc_m, dry_out)
        shutil.copy2(dry_out, STEMS_DIR / f"09_主唱人声_{tag}_Dry_Vocal.wav")

        voc_wet = pad_to(mj.add_dark_silk_hall_reverb(voc_m, sr=44100, wet=0.16, rt60=1.95, predelay_ms=28.0), n_len)
        v_gain = 10.0 ** (cfg["vocal_gain_db"] / 20.0)

        # Mix A: 100% User's Exact Locked Instrumental + Singer
        mix_user = voc_wet * v_gain + user_inst_aligned * 0.90
        pk_a = float(np.max(np.abs(mix_user)))
        if pk_a > 0.93:
            mix_user = mix_user * (0.93 / pk_a)
        out_a = OUT_DIR / f"不再喜欢你_{tag}_你的锁定伴奏直混版.wav"
        mj.save_wav16(mix_user, out_a)

        # Mix B: Hybrid Studio Master (User's locked stems + ACE-Step studio polish) + Singer
        mix_hyb = voc_wet * v_gain + hybrid_inst * 0.92
        pk_b = float(np.max(np.abs(mix_hyb)))
        if pk_b > 0.93:
            mix_hyb = mix_hyb * (0.93 / pk_b)
        out_b = OUT_DIR / f"不再喜欢你_{tag}_唱片融合母带版.wav"
        mj.save_wav16(mix_hyb, out_b)

        print(f"[SAVED] {out_a.name} & {out_b.name}", flush=True)

    print("[ALL DONE] Jay Chou & JJ Lin SOTA48k masters ready!", flush=True)


if __name__ == "__main__":
    main()
