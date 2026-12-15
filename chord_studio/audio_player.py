"""
V4 Complete Interactive Producer Mixer & Real Sampled Instrument Engine (FluidSynth 2.6.4).
- 1.2 GB Yamaha C5 Concert Grand Piano (SalamanderGrandPiano V3)
- 206 MB MuseScore_General.sf2 (preferred) / GeneralUser-GS.sf2 (fallback)
- Full per-track interactive Mixer Console:
    piano, cello, strings, guitar (nylon/steel), bass, drums (soft/ballad),
    melody (9 real instruments), rain ambience, and user-uploaded Custom Audio Injection!
- Supports per-track ON/OFF, Volume (0-150%), Solo (S), Pan, dynamic Master Reverb,
  Bass Warmth, and Treble Softness, plus sample-aligned multitrack STEM export.
"""
from __future__ import annotations

import copy
import ctypes
import math
import os
import threading
import wave
import winsound
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly, sosfilt

SR = 44100
HERE = Path(__file__).resolve().parent
STUDIO_ROOT = HERE.parent
SOUNDFONT_DIR = STUDIO_ROOT / "soundfonts"
INJECT_DIR = HERE / "injected_audio"
INJECT_DIR.mkdir(parents=True, exist_ok=True)

FLUID_BIN_DIR = SOUNDFONT_DIR / "fluidsynth" / "fluidsynth-v2.6.4-win10-x64-cpp11" / "bin"
PIANO_SF2 = SOUNDFONT_DIR / "SalamanderGrandPiano-SF2-V3+20200602" / "SalamanderGrandPiano-V3+20200602.sf2"
MUSESCORE_SF2 = SOUNDFONT_DIR / "MuseScore_General.sf2"
GM_FALLBACK_SF2 = SOUNDFONT_DIR / "GeneralUser-GS.sf2"

_PLAY_LOCK = threading.Lock()
_SYNTH_LOCK = threading.Lock()
_SLOT = 0

INSTRUMENT_PRESETS: dict[str, dict[str, Any]] = {
    "warm_piano": {"label": "柔和原声三角钢琴（推荐·不盖低音）", "sf": "piano", "bank": 0, "prog": 0,  "vel_boost": 0.78, "pan": 64, "pedal": True},
    "cello":      {"label": "深沉独奏大提琴 Cello（极催泪）",    "sf": "gm",    "bank": 0, "prog": 42, "vel_boost": 0.96, "pan": 60, "pedal": False},
    "piano":      {"label": "雅马哈 C5 亮三角钢琴",                "sf": "piano", "bank": 0, "prog": 0,  "vel_boost": 0.98, "pan": 64, "pedal": True},
    "nylon":      {"label": "古典尼龙弦吉他 Nylon",                "sf": "gm",    "bank": 0, "prog": 24, "vel_boost": 0.98, "pan": 62, "pedal": True},
    "guitar":     {"label": "原声钢弦木吉他 Steel",                "sf": "gm",    "bank": 0, "prog": 25, "vel_boost": 1.00, "pan": 62, "pedal": True},
    "flute":      {"label": "音乐厅长笛 Flute",                    "sf": "gm",    "bank": 0, "prog": 73, "vel_boost": 0.86, "pan": 66, "pedal": False},
    "violin":     {"label": "独奏小提琴 Violin",                   "sf": "gm",    "bank": 0, "prog": 40, "vel_boost": 0.86, "pan": 66, "pedal": False},
    "harp":       {"label": "交响竖琴 Harp",                       "sf": "gm",    "bank": 0, "prog": 46, "vel_boost": 0.96, "pan": 64, "pedal": True},
    "epiano":     {"label": "温暖罗德电钢 Rhodes",                 "sf": "gm",    "bank": 0, "prog": 4,  "vel_boost": 0.92, "pan": 64, "pedal": True},
}

def _default_sections(vals: dict[str, tuple[bool, int]] | None = None) -> dict[str, dict[str, Any]]:
    base = {
        "intro":  {"on": True, "vol": 100},
        "verse":  {"on": True, "vol": 100},
        "pre":    {"on": True, "vol": 100},
        "chorus": {"on": True, "vol": 100},
        "bridge": {"on": True, "vol": 100},
        "outro":  {"on": True, "vol": 100},
    }
    if vals:
        for k, (on, v) in vals.items():
            base[k] = {"on": bool(on), "vol": int(v)}
    return base


DEFAULT_MIXER: dict[str, Any] = {
    "piano":   {"enabled": True,  "solo": False, "volume": 100, "pan": -6,  "octave": 0, "sections": _default_sections()},
    "cello":   {"enabled": True,  "solo": False, "volume": 80,  "pan": -10, "scope": "all", "style": "pad_long", "fadeIn": 65, "sections": _default_sections()},
    "strings": {"enabled": True,  "solo": False, "volume": 62,  "pan": 12,  "sections": _default_sections()},
    "guitar":  {"enabled": True,  "solo": False, "volume": 67,  "pan": 18,  "tone": "nylon", "sections": _default_sections()},
    "bass":    {"enabled": True,  "solo": False, "volume": 105, "pan": 0,   "sections": _default_sections()},
    "drums":   {"enabled": True,  "solo": False, "volume": 72,  "pan": 0,   "mode": "soft", "sections": _default_sections()},
    "melody":  {"enabled": True,  "solo": False, "volume": 110, "pan": 4,   "instrument": "warm_piano", "sections": _default_sections()},
    "rain":    {
        "enabled": True, "solo": False, "volume": 35,
        "sections": _default_sections({
            "intro":  (True,  20),
            "verse":  (True,  10),
            "pre":    (True,  25),
            "chorus": (False, 0),
            "bridge": (True,  40),
            "outro":  (True,  60),
        }),
    },
    "custom":  {"enabled": False, "solo": False, "volume": 90,  "startBeat": 0.0, "loop": False, "filename": "", "sections": _default_sections()},
    "master":  {"reverb": 32, "bassWarmth": 55, "trebleSoftness": 50},
}


def merge_mixer(user_mixer: dict | None = None, style: str | None = None, melody_enabled: bool | None = None, lead_instrument: str | None = None) -> dict[str, Any]:
    m = copy.deepcopy(DEFAULT_MIXER)
    if user_mixer:
        for k, v in user_mixer.items():
            if k in m and isinstance(v, dict):
                for fk, fv in v.items():
                    if fk == "sections" and isinstance(fv, dict) and isinstance(m[k].get("sections"), dict):
                        for sk, sv in fv.items():
                            if sk in m[k]["sections"] and isinstance(sv, dict):
                                m[k]["sections"][sk].update(sv)
                    else:
                        m[k][fk] = fv
    else:
        # Backwards compatibility with legacy style presets when mixer is omitted
        if style == "cello_piano":
            m["guitar"]["enabled"] = False
            m["bass"]["enabled"] = False
            m["drums"]["enabled"] = False
        elif style == "guitar":
            m["strings"]["enabled"] = False
            m["bass"]["enabled"] = False
            m["drums"]["enabled"] = False
        elif style in ("piano_solo", "arpeggio", "block"):
            m["cello"]["enabled"] = False
            m["strings"]["enabled"] = False
            m["guitar"]["enabled"] = False
            m["bass"]["enabled"] = False
            m["drums"]["enabled"] = False
    if melody_enabled is not None and (not user_mixer or "melody" not in user_mixer):
        m["melody"]["enabled"] = bool(melody_enabled)
    if lead_instrument and (not user_mixer or "melody" not in user_mixer):
        m["melody"]["instrument"] = str(lead_instrument)
    return m


def _track_is_audible(mixer: dict[str, Any], name: str) -> bool:
    track_keys = ("piano", "cello", "strings", "guitar", "bass", "drums", "melody", "rain", "custom")
    any_solo = any(bool(mixer.get(k, {}).get("solo", False)) for k in track_keys)
    t = mixer.get(name, {})
    if any_solo:
        return bool(t.get("solo", False))
    return bool(t.get("enabled", False))


def _active_orch_sf2() -> Path:
    if MUSESCORE_SF2.exists() and MUSESCORE_SF2.stat().st_size >= 215_000_000:
        return MUSESCORE_SF2
    return GM_FALLBACK_SF2


# ---------------------------------------------------------------------------
# Dynamic Mastering EQ + Natural Autumn Rain Generator + Custom Audio Loader
# ---------------------------------------------------------------------------
def _biquad_highpass(fc: float, q: float = 0.707) -> np.ndarray:
    w0 = 2.0 * math.pi * fc / SR
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * q)
    b0, b1, b2 = (1.0 + c) / 2.0, -(1.0 + c), (1.0 + c) / 2.0
    a0, a1, a2 = 1.0 + alpha, -2.0 * c, 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_lowpass(fc: float, q: float = 0.707) -> np.ndarray:
    w0 = 2.0 * math.pi * fc / SR
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * q)
    b0, b1, b2 = (1.0 - c) / 2.0, 1.0 - c, (1.0 - c) / 2.0
    a0, a1, a2 = 1.0 + alpha, -2.0 * c, 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_peaking(fc: float, gain_db: float, q: float = 1.0) -> np.ndarray:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * fc / SR
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * q)
    b0, b1, b2 = 1.0 + alpha * a, -2.0 * c, 1.0 - alpha * a
    a0, a1, a2 = 1.0 + alpha / a, -2.0 * c, 1.0 - alpha / a
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_highshelf(fc: float, gain_db: float, slope: float = 0.75) -> np.ndarray:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * fc / SR
    c, s = math.cos(w0), math.sin(w0)
    alpha = (s / 2.0) * math.sqrt((a + 1.0 / a) * (1.0 / slope - 1.0) + 2.0)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a) * alpha
    b0 = a * ((a + 1.0) + (a - 1.0) * c + two_sqrt_a_alpha)
    b1 = -2.0 * a * ((a - 1.0) + (a + 1.0) * c)
    b2 = a * ((a + 1.0) + (a - 1.0) * c - two_sqrt_a_alpha)
    a0 = (a + 1.0) - (a - 1.0) * c + two_sqrt_a_alpha
    a1 = 2.0 * ((a - 1.0) - (a + 1.0) * c)
    a2 = (a + 1.0) - (a - 1.0) * c - two_sqrt_a_alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _apply_dynamic_master_eq(buf: np.ndarray, bass_warmth: float = 62.0, treble_softness: float = 58.0) -> np.ndarray:
    if len(buf) < 32:
        return buf
    # bass_warmth 0..100 -> -2.0 dB .. +5.5 dB at 115Hz
    bass_db = -2.0 + (float(np.clip(bass_warmth, 0.0, 100.0)) / 100.0) * 7.5
    # treble_softness 0..100 -> +2.0 dB (bright) .. -6.0 dB (deep velvet)
    soft_norm = float(np.clip(treble_softness, 0.0, 100.0)) / 100.0
    mid_hi_db = 1.2 - soft_norm * 4.8
    shelf_db = 2.0 - soft_norm * 8.0
    sos = np.vstack([
        _biquad_highpass(28.0, 0.707),
        _biquad_peaking(115.0, bass_db, 0.80),
        _biquad_peaking(265.0, -1.0, 1.15),
        _biquad_peaking(2900.0, mid_hi_db, 0.90),
        _biquad_highshelf(5000.0, shelf_db, 0.72),
    ])
    out = np.empty_like(buf, dtype=np.float32)
    out[:, 0] = sosfilt(sos, buf[:, 0].astype(np.float64)).astype(np.float32)
    out[:, 1] = sosfilt(sos, buf[:, 1].astype(np.float64)).astype(np.float32)
    return out


def _soft_master_normalize(buf: np.ndarray, target_peak: float = 0.88) -> np.ndarray:
    peak = float(np.max(np.abs(buf)))
    if peak < 1e-6:
        return buf
    scaled = buf * (target_peak / peak)
    return np.tanh(scaled * 1.05).astype(np.float32) * (target_peak / math.tanh(1.05))


SECTION_RANGES = [
    ("intro",  0.0,   16.0),
    ("verse",  16.0,  48.0),
    ("pre",    48.0,  64.0),
    ("chorus", 64.0,  96.0),
    ("intro",  96.0,  112.0),   # 15s Solo Cello & Piano Interlude
    ("verse",  112.0, 128.0),   # Verse 2
    ("pre",    128.0, 144.0),   # Pre-Chorus 2
    ("chorus", 144.0, 176.0),   # Chorus 2
    ("bridge", 176.0, 192.0),   # Bridge
    ("chorus", 192.0, 208.0),   # Final Chorus
    ("outro",  208.0, 999.0),   # Outro (3:22 total!)
]


def _section_key_for_beat(abs_beat: float) -> str:
    for sk, b0, b1 in SECTION_RANGES:
        if b0 <= abs_beat < b1:
            return sk
    return "outro"


def _section_gain_for_beat(track_cfg: dict[str, Any], abs_beat: float) -> float:
    secs = track_cfg.get("sections")
    if not isinstance(secs, dict):
        return 1.0
    sk = _section_key_for_beat(abs_beat)
    sc = secs.get(sk)
    if not isinstance(sc, dict):
        return 1.0
    if not sc.get("on", True):
        return 0.0
    return float(np.clip(float(sc.get("vol", 100)) / 100.0, 0.0, 1.5))


def _build_section_envelope(
    total_samples: int,
    start_beat: float,
    bpm: float,
    sections_cfg: dict[str, Any] | None,
    fade_s: float = 0.85,
) -> np.ndarray:
    """Smooth sample-by-sample gain curve across Intro / Verse / Pre / Chorus / Outro with cosine crossfades."""
    if not isinstance(sections_cfg, dict) or total_samples <= 0:
        return np.ones(max(1, total_samples), dtype=np.float32)

    sec_per_beat = 60.0 / bpm
    t_beats = start_beat + (np.arange(total_samples, dtype=np.float64) / SR) / sec_per_beat
    env = np.ones(total_samples, dtype=np.float64)

    def sec_val(sk: str) -> float:
        sc = sections_cfg.get(sk, {})
        if not sc.get("on", True):
            return 0.0
        return float(np.clip(float(sc.get("vol", 100)) / 100.0, 0.0, 1.5))

    for sk, b0, b1 in SECTION_RANGES:
        mask = (t_beats >= b0) & (t_beats < b1)
        env[mask] = sec_val(sk)

    # Apply smooth cosine crossfade across every section boundary (216-beat 3:22 full single!)
    half_fade = max(16, int(round(fade_s * 0.5 * SR)))
    boundaries = [
        (16.0,  "intro",  "verse"),
        (48.0,  "verse",  "pre"),
        (64.0,  "pre",    "chorus"),
        (96.0,  "chorus", "intro"),
        (112.0, "intro",  "verse"),
        (128.0, "verse",  "pre"),
        (144.0, "pre",    "chorus"),
        (176.0, "chorus", "bridge"),
        (192.0, "bridge", "chorus"),
        (208.0, "chorus", "outro"),
    ]
    for b_cut, s_left, s_right in boundaries:
        v_left, v_right = sec_val(s_left), sec_val(s_right)
        if abs(v_left - v_right) < 1e-4:
            continue
        center = int(round((b_cut - start_beat) * sec_per_beat * SR))
        i0 = max(0, center - half_fade)
        i1 = min(total_samples, center + half_fade)
        if i1 > i0:
            u = (np.arange(i0, i1, dtype=np.float64) - (center - half_fade)) / float(2 * half_fade)
            u = np.clip(u, 0.0, 1.0)
            env[i0:i1] = v_left + (v_right - v_left) * (0.5 - 0.5 * np.cos(np.pi * u))

    return env.astype(np.float32)


def render_autumn_rain(
    total_samples: int,
    volume_pct: float = 35.0,
    start_beat: float = 0.0,
    bpm: float = 64.0,
    sections_cfg: dict[str, Any] | None = None,
) -> np.ndarray:
    """
    Warm, natural stereo autumn rain ambience with smooth per-section ON/OFF & volume automation!
    Zero harsh hiss, smooth cinema crossfades between Intro / Verse / Pre-Chorus / Chorus / Outro.
    """
    if total_samples <= 0 or volume_pct <= 0.1:
        return np.zeros((max(1, total_samples), 2), dtype=np.float32)
    rng = np.random.default_rng(1215)
    raw = rng.standard_normal((total_samples, 2)).astype(np.float64)
    sos = np.vstack([
        _biquad_highpass(160.0, 0.7),
        _biquad_lowpass(2400.0, 0.65),
        _biquad_lowpass(1400.0, 0.7),
    ])
    rain = np.empty((total_samples, 2), dtype=np.float32)
    rain[:, 0] = sosfilt(sos, raw[:, 0]).astype(np.float32)
    rain[:, 1] = sosfilt(sos, raw[:, 1]).astype(np.float32)
    t = np.arange(total_samples, dtype=np.float32) / SR
    swell = 0.84 + 0.16 * np.sin(2.0 * np.pi * 0.11 * t)
    fade_n = min(total_samples // 4, int(1.2 * SR))
    if fade_n > 10:
        swell[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        swell[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    sec_env = _build_section_envelope(total_samples, start_beat, bpm, sections_cfg, fade_s=1.0)
    rain *= (swell * sec_env)[:, None]
    peak = float(np.max(np.abs(rain)))
    if peak > 1e-6:
        # Normalize relative to steady rain ceiling so lowering one section genuinely makes it quieter
        base_peak = float(np.max(np.abs(rain / np.maximum(sec_env[:, None], 1e-3))))
        denom = max(base_peak, peak)
        rain = rain * (0.16 * (float(volume_pct) / 100.0) / denom)
    return rain


def decode_audio_to_stereo_44k(file_path: Path) -> np.ndarray:
    """Decode uploaded WAV/MP3/FLAC/OGG into float32 stereo 44.1kHz array [-1, 1]."""
    ext = file_path.suffix.lower()
    if ext == ".wav":
        with wave.open(str(file_path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr_in = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        elif sw == 1:
            arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sw}")
        arr = arr.reshape(-1, ch)
    else:
        import torchaudio
        wav_t, sr_in = torchaudio.load(str(file_path))
        arr = wav_t.numpy().T.astype(np.float32)

    if arr.ndim == 1:
        arr = np.column_stack((arr, arr))
    elif arr.shape[1] == 1:
        arr = np.column_stack((arr[:, 0], arr[:, 0]))
    elif arr.shape[1] > 2:
        arr = arr[:, :2]

    if sr_in != SR and len(arr) > 0:
        g = math.gcd(int(sr_in), SR)
        up, down = SR // g, int(sr_in) // g
        arr_l = resample_poly(arr[:, 0], up, down).astype(np.float32)
        arr_r = resample_poly(arr[:, 1], up, down).astype(np.float32)
        arr = np.column_stack((arr_l, arr_r))
    return arr


def save_uploaded_custom_audio(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    safe = "".join(c for c in Path(filename).name if c not in r'\/:*?"<>|') or "custom_audio.wav"
    tmp_path = INJECT_DIR / f"_raw_{safe}"
    tmp_path.write_bytes(raw_bytes)
    try:
        arr = decode_audio_to_stereo_44k(tmp_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    # Normalize custom audio gently to 0.85 peak and store canonical WAV
    peak = float(np.max(np.abs(arr))) if len(arr) else 0.0
    if peak > 1e-6:
        arr = arr * (0.85 / peak)
    out_name = f"{Path(safe).stem}.wav"
    out_path = INJECT_DIR / out_name
    save_wav(arr, out_path)
    return {
        "ok": True,
        "filename": out_name,
        "duration": round(len(arr) / float(SR), 2),
        "path": str(out_path),
    }


def render_custom_audio_track(
    total_samples: int,
    custom_cfg: dict[str, Any],
    start_beat_window: float,
    bpm: float,
) -> np.ndarray:
    buf = np.zeros((max(1, total_samples), 2), dtype=np.float32)
    fname = str(custom_cfg.get("filename", "")).strip()
    vol = float(custom_cfg.get("volume", 95.0)) / 100.0
    if not fname or vol <= 0.001:
        return buf
    fpath = INJECT_DIR / Path(fname).name
    if not fpath.exists():
        return buf
    clip = decode_audio_to_stereo_44k(fpath)
    if len(clip) == 0:
        return buf

    sec_per_beat = 60.0 / bpm
    inject_beat = float(custom_cfg.get("startBeat", 0.0))
    offset_s = (inject_beat - start_beat_window) * sec_per_beat
    offset_idx = int(round(offset_s * SR))
    loop = bool(custom_cfg.get("loop", False))

    if loop:
        pos = offset_idx
        while pos < total_samples:
            src_start = max(0, -pos)
            dst_start = max(0, pos)
            n = min(len(clip) - src_start, total_samples - dst_start)
            if n > 0:
                buf[dst_start:dst_start + n] += clip[src_start:src_start + n] * (vol * 0.42)
            pos += len(clip)
    else:
        src_start = max(0, -offset_idx)
        dst_start = max(0, offset_idx)
        n = min(len(clip) - src_start, total_samples - dst_start)
        if n > 0:
            buf[dst_start:dst_start + n] += clip[src_start:src_start + n] * (vol * 0.42)
    sec_env = _build_section_envelope(total_samples, start_beat_window, bpm, custom_cfg.get("sections"), fade_s=0.6)
    return buf * sec_env[:, None]


# ---------------------------------------------------------------------------
# In-Memory FluidSynth Studio Engine (Singleton)
# ---------------------------------------------------------------------------
class _FluidEngine:
    def __init__(self):
        self.dll = None
        self.settings = None
        self.synth = None
        self.id_piano = -1
        self.id_gm = -1
        self.orch_sf2_name = ""
        self.ready = False
        self.engine_name = "Unavailable"
        self._init()

    def _init(self):
        dll_path = FLUID_BIN_DIR / "libfluidsynth-3.dll"
        if not dll_path.exists():
            fluid_root = SOUNDFONT_DIR / "fluidsynth"
            if fluid_root.exists():
                found = next(fluid_root.rglob("libfluidsynth-3.dll"), None)
                if found is not None:
                    dll_path = found
        if not dll_path.exists():
            return
        os.add_dll_directory(str(dll_path.parent))
        dll = ctypes.CDLL(str(dll_path))

        dll.new_fluid_settings.restype = ctypes.c_void_p
        dll.fluid_settings_setnum.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
        dll.fluid_settings_setint.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        dll.new_fluid_synth.argtypes = [ctypes.c_void_p]
        dll.new_fluid_synth.restype = ctypes.c_void_p
        dll.fluid_synth_sfload.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        dll.fluid_synth_sfload.restype = ctypes.c_int
        dll.fluid_synth_program_select.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_noteon.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_noteoff.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_cc.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_system_reset.argtypes = [ctypes.c_void_p]
        dll.fluid_synth_reverb_on.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_chorus_on.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        dll.fluid_synth_set_reverb_group_roomsize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double]
        dll.fluid_synth_set_reverb_group_damp.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double]
        dll.fluid_synth_set_reverb_group_width.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double]
        dll.fluid_synth_set_reverb_group_level.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double]
        dll.fluid_synth_write_float.argtypes = [
            ctypes.c_void_p, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
        ]

        settings = dll.new_fluid_settings()
        dll.fluid_settings_setnum(settings, b"synth.sample-rate", float(SR))
        dll.fluid_settings_setnum(settings, b"synth.gain", 0.80)
        dll.fluid_settings_setint(settings, b"synth.polyphony", 256)
        dll.fluid_settings_setint(settings, b"synth.reverb.active", 1)
        dll.fluid_settings_setint(settings, b"synth.chorus.active", 0)

        synth = dll.new_fluid_synth(settings)
        orch_sf2 = _active_orch_sf2()
        id_gm = dll.fluid_synth_sfload(synth, str(orch_sf2).encode("utf-8"), 0) if orch_sf2.exists() else -1
        if id_gm < 0 and orch_sf2 != GM_FALLBACK_SF2 and GM_FALLBACK_SF2.exists():
            orch_sf2 = GM_FALLBACK_SF2
            id_gm = dll.fluid_synth_sfload(synth, str(orch_sf2).encode("utf-8"), 0)
        id_piano = dll.fluid_synth_sfload(synth, str(PIANO_SF2).encode("utf-8"), 0) if PIANO_SF2.exists() else -1
        if id_piano < 0 and id_gm < 0:
            return

        self.dll = dll
        self.settings = settings
        self.synth = synth
        self.id_gm = id_gm
        self.id_piano = id_piano if id_piano >= 0 else id_gm
        self.orch_sf2_name = orch_sf2.name if orch_sf2.exists() else ""
        self.ready = True
        if id_piano >= 0:
            self.engine_name = f"FluidSynth 2.6.4 + 雅马哈C5三角钢琴(1.2GB) + {self.orch_sf2_name}"
        else:
            self.engine_name = f"FluidSynth 2.6.4 + {self.orch_sf2_name} (极速体验版)"

    def _select_channel(self, ch: int, sf_key: str, bank: int, prog: int, pan: int = 64, vol: int = 100, rev_send: int = 42):
        sf_id = self.id_piano if sf_key == "piano" else (self.id_gm if self.id_gm >= 0 else self.id_piano)
        if sf_key == "piano" and self.id_piano == self.id_gm:
            bank, prog = 0, 0
        self.dll.fluid_synth_program_select(self.synth, ch, sf_id, bank, prog)
        self.dll.fluid_synth_cc(self.synth, ch, 10, int(np.clip(pan, 0, 127)))
        self.dll.fluid_synth_cc(self.synth, ch, 7, int(np.clip(vol, 0, 127)))
        self.dll.fluid_synth_cc(self.synth, ch, 11, 127)
        self.dll.fluid_synth_cc(self.synth, ch, 91, int(np.clip(rev_send, 0, 127)))
        self.dll.fluid_synth_cc(self.synth, ch, 93, 0)

    def render_events(
        self,
        events: list[tuple[int, int, str, int, int, int]],
        total_samples: int,
        mixer: dict[str, Any] | None = None,
        only_channels: set[int] | None = None,
        normalize: bool = True,
        apply_eq: bool = True,
    ) -> np.ndarray:
        if not self.ready or total_samples <= 0:
            return np.zeros((max(1, total_samples), 2), dtype=np.float32)

        mx = merge_mixer(mixer)
        lead_key = str(mx["melody"].get("instrument", "warm_piano"))
        inst = INSTRUMENT_PRESETS.get(lead_key, INSTRUMENT_PRESETS["warm_piano"])
        guitar_prog = 25 if mx["guitar"].get("tone") == "steel" else 24

        def vol_cc(base: float, track_name: str) -> int:
            pct = float(mx[track_name].get("volume", 100)) / 100.0
            return int(np.clip(round(base * pct), 0, 127))

        def pan_cc(track_name: str, default_offset: int = 0) -> int:
            off = int(mx[track_name].get("pan", default_offset))
            return int(np.clip(64 + off, 10, 118))

        reverb_pct = float(mx["master"].get("reverb", 36)) / 100.0
        reverb_room = 0.42 + reverb_pct * 0.45
        reverb_level = 0.04 + reverb_pct * 0.62
        rev_send_scale = 0.35 + reverb_pct * 1.15

        filtered = [e for e in events if (only_channels is None or e[3] in only_channels)]

        with _SYNTH_LOCK:
            dll = self.dll
            synth = self.synth
            dll.fluid_synth_system_reset(synth)

            dll.fluid_synth_reverb_on(synth, -1, 1 if reverb_pct > 0.01 else 0)
            dll.fluid_synth_chorus_on(synth, -1, 0)
            dll.fluid_synth_set_reverb_group_roomsize(synth, -1, float(reverb_room))
            dll.fluid_synth_set_reverb_group_damp(synth, -1, 0.40)
            dll.fluid_synth_set_reverb_group_width(synth, -1, 0.90)
            dll.fluid_synth_set_reverb_group_level(synth, -1, float(reverb_level))

            # Exact loudness calibration between Salamander Grand Piano & MuseScore_General.sf2
            # (MuseScore Cello/Bass are ~12dB hotter than Salamander Piano, so scale cleanly!)
            is_ms = (self.orch_sf2_name == MUSESCORE_SF2.name)
            cello_base  = 86 if is_ms else 96
            bass_base   = 66 if is_ms else 108
            guitar_base = 82 if is_ms else 112
            str_base    = 94 if is_ms else 94
            drum_base   = 96 if is_ms else 90
            mel_base    = 118 if inst["sf"] == "piano" else (58 if is_ms else 98)

            self._select_channel(0, "piano", 0, 0,  pan=pan_cc("piano", -6),   vol=vol_cc(116, "piano"),    rev_send=int(38 * rev_send_scale))
            self._select_channel(1, "piano", 0, 0,  pan=pan_cc("piano", 4),    vol=vol_cc(100, "piano"),    rev_send=int(42 * rev_send_scale))
            self._select_channel(2, "gm",    0, 42, pan=pan_cc("cello", -10),  vol=vol_cc(cello_base, "cello"),   rev_send=int(48 * rev_send_scale))
            self._select_channel(3, "gm",    0, 49, pan=pan_cc("strings", 12), vol=vol_cc(str_base, "strings"),   rev_send=int(56 * rev_send_scale))
            self._select_channel(4, "gm",    0, guitar_prog, pan=pan_cc("guitar", 18), vol=vol_cc(guitar_base, "guitar"), rev_send=int(34 * rev_send_scale))
            self._select_channel(
                5,
                inst["sf"],
                int(inst["bank"]),
                int(inst["prog"]),
                pan=pan_cc("melody", 4),
                vol=vol_cc(mel_base, "melody"),
                rev_send=int(40 * rev_send_scale),
            )
            self._select_channel(6, "gm",    0, 33, pan=pan_cc("bass", 0),     vol=vol_cc(bass_base, "bass"),     rev_send=int(14 * rev_send_scale))
            self._select_channel(7, "gm",    0, 41, pan=pan_cc("strings", -12),vol=vol_cc(68, "strings"),         rev_send=int(48 * rev_send_scale))
            if self.id_gm >= 0:
                self._select_channel(9, "gm", 128, 0, pan=pan_cc("drums", 0),  vol=vol_cc(drum_base, "drums"),    rev_send=int(24 * rev_send_scale))

            events_sorted = sorted(filtered, key=lambda e: (e[0], e[1]))
            left = np.zeros(total_samples, dtype=np.float32)
            right = np.zeros(total_samples, dtype=np.float32)

            pos = 0
            ev_idx = 0
            n_ev = len(events_sorted)

            while pos < total_samples:
                while ev_idx < n_ev and events_sorted[ev_idx][0] <= pos:
                    _, _, kind, ch, a1, a2 = events_sorted[ev_idx]
                    if kind == "noteon":
                        dll.fluid_synth_noteon(synth, ch, int(np.clip(a1, 0, 127)), int(np.clip(a2, 1, 127)))
                    elif kind == "noteoff":
                        dll.fluid_synth_noteoff(synth, ch, int(np.clip(a1, 0, 127)))
                    elif kind == "cc":
                        dll.fluid_synth_cc(synth, ch, int(np.clip(a1, 0, 127)), int(np.clip(a2, 0, 127)))
                    ev_idx += 1

                next_pos = total_samples
                if ev_idx < n_ev:
                    next_pos = min(total_samples, events_sorted[ev_idx][0])
                chunk = max(1, next_pos - pos)
                while chunk > 0:
                    step = min(chunk, 4096)
                    dll.fluid_synth_write_float(
                        synth,
                        step,
                        left.ctypes.data + pos * 4, 0, 1,
                        right.ctypes.data + pos * 4, 0, 1,
                    )
                    pos += step
                    chunk -= step

        buf = np.column_stack((left, right))
        if apply_eq:
            buf = _apply_dynamic_master_eq(
                buf,
                bass_warmth=float(mx["master"].get("bassWarmth", 62)),
                treble_softness=float(mx["master"].get("trebleSoftness", 58)),
            )
        if normalize:
            buf = _soft_master_normalize(buf, target_peak=0.88)
        return buf


_ENGINE: _FluidEngine | None = None
_ENGINE_INIT_LOCK = threading.Lock()


def get_engine() -> _FluidEngine:
    global _ENGINE
    if _ENGINE is None:
        with _ENGINE_INIT_LOCK:
            if _ENGINE is None:
                _ENGINE = _FluidEngine()
    return _ENGINE


def get_engine_info() -> dict[str, Any]:
    eng = get_engine()
    custom_files = [p.name for p in sorted(INJECT_DIR.glob("*.wav")) if not p.name.startswith("_")]
    return {
        "ready": eng.ready,
        "engine": eng.engine_name,
        "piano_sf2": PIANO_SF2.name if PIANO_SF2.exists() else None,
        "orch_sf2": eng.orch_sf2_name,
        "instruments": [{"id": k, "label": v["label"]} for k, v in INSTRUMENT_PRESETS.items()],
        "default_mixer": DEFAULT_MIXER,
        "custom_files": custom_files,
    }


# ---------------------------------------------------------------------------
# Performance Schedulers (Mixer-Aware!)
# ---------------------------------------------------------------------------
def _micro_offset(seed_val: int, max_ms: float = 11.0) -> int:
    h = ((seed_val * 2654435761) & 0xFFFFFFFF) / 4294967295.0
    ms = (h - 0.35) * max_ms
    return int(round(ms * SR / 1000.0))


def _schedule_note(events: list, ch: int, midi: int, vel: int, start_s: float, dur_s: float, jitter_seed: int = 0, jitter_ms: float = 7.5):
    s0 = max(0, int(round(start_s * SR)) + (_micro_offset(jitter_seed, jitter_ms) if jitter_ms > 0 else 0))
    s1 = max(s0 + int(0.05 * SR), int(round((start_s + max(0.06, dur_s)) * SR)))
    v = int(np.clip(round(vel), 18, 124))
    events.append((s0, 2, "noteon", ch, int(np.clip(midi, 21, 108)), v))
    events.append((s1, 1, "noteoff", ch, int(np.clip(midi, 21, 108)), 0))


def _schedule_pedal(events: list, ch: int, start_s: float, dur_s: float, depth: int = 122):
    if start_s > 0.04:
        events.append((max(0, int(round((start_s - 0.032) * SR))), 0, "cc", ch, 64, 0))
    press_s = max(0, int(round((start_s + 0.022) * SR)))
    events.append((press_s, 0, "cc", ch, 64, depth))
    rel_s = max(press_s + 100, int(round((start_s + max(0.16, dur_s) - 0.034) * SR)))
    events.append((rel_s, 0, "cc", ch, 64, 0))


def _section_for_beat(abs_beat: float) -> str:
    if abs_beat < 16.0:
        return "intro"
    if abs_beat < 32.0:
        return "verse_a"
    if abs_beat < 48.0:
        return "verse_b"
    if abs_beat < 64.0:
        return "pre_chorus"
    if abs_beat < 96.0:
        return "chorus"
    if abs_beat < 112.0:
        return "intro"       # 15s Solo Cello & Piano Interlude!
    if abs_beat < 128.0:
        return "verse_b"     # Verse 2
    if abs_beat < 144.0:
        return "pre_chorus"  # Pre-Chorus 2
    if abs_beat < 176.0:
        return "chorus"      # Chorus 2
    if abs_beat < 192.0:
        return "bridge"      # Bridge
    if abs_beat < 208.0:
        return "chorus"      # Final Chorus
    return "outro"


def _warm_string_note(m: int) -> int:
    while m > 62:
        m -= 12
    while m < 43:
        m += 12
    return m


def _schedule_guitar_track(events: list, midis: list[int], start_s: float, dur_beats: float, bpm: float, vel: float, mode: str, seed: int):
    sec_per_beat = 60.0 / bpm
    g_notes = []
    for m in midis:
        gm = m
        while gm < 43:
            gm += 12
        while gm > 72:
            gm -= 12
        g_notes.append(gm)
    g_notes = sorted(set(g_notes))[:5]
    if not g_notes:
        return

    if mode == "pick":
        beats_pos = [0.0, 0.75, 1.5, 2.0, 3.0, 3.5] if dur_beats >= 3.5 else [0.0, 0.75, 1.5]
        for i, pb in enumerate(beats_pos):
            if pb >= dur_beats - 0.1:
                break
            gm = g_notes[i % len(g_notes)]
            _schedule_note(events, 4, gm, int(vel * (0.88 if i == 0 else 0.74)), start_s + pb * sec_per_beat, 1.15 * sec_per_beat, seed * 19 + i, 8.0)
    else:
        for i, gm in enumerate(g_notes):
            _schedule_note(events, 4, gm, int(vel * (0.92 if i == 0 else 0.78)), start_s + i * 0.018, max(0.55, dur_beats * sec_per_beat * 0.72), seed * 13 + i, 5.0)
        if dur_beats >= 2.0:
            for i, gm in enumerate(g_notes[1:]):
                _schedule_note(events, 4, gm, int(vel * 0.70), start_s + 1.5 * sec_per_beat + i * 0.015, 0.6 * sec_per_beat, seed * 17 + i, 6.0)


def _schedule_cinematic_piano(events: list, midis: list[int], start_s: float, dur_beats: float, bpm: float, base_vel: float, section: str, slot_idx: int, octave_shift: int = 0):
    shifted = [m + octave_shift * 12 for m in midis]
    sec_per_beat = 60.0 / bpm
    dur_s = dur_beats * sec_per_beat
    _schedule_pedal(events, 0, start_s, dur_s, depth=122)

    bass = shifted[0]
    upper = shifted[1:] if len(shifted) > 1 else [shifted[0] + 12]
    low_bass = bass - 12 if bass >= 38 else bass

    if section == "intro":
        _schedule_note(events, 0, low_bass, int(base_vel * 1.06), start_s, dur_s * 0.96, slot_idx * 13, 4.0)
        for i, m in enumerate(shifted):
            roll = 0.020 + i * 0.032
            v = base_vel * (0.86 if i == 0 else (0.58 if i == len(shifted) - 1 else 0.64))
            _schedule_note(events, 0, m, int(v), start_s + roll, max(0.75, dur_s - roll - 0.06), slot_idx * 19 + i, 6.0)
        if dur_beats >= 3.5 and len(upper) >= 2:
            _schedule_note(events, 0, upper[0], int(base_vel * 0.56), start_s + 2.0 * sec_per_beat, 1.4 * sec_per_beat, slot_idx * 29 + 1, 9.0)
            _schedule_note(events, 0, upper[-1], int(base_vel * 0.54), start_s + 2.75 * sec_per_beat, 1.1 * sec_per_beat, slot_idx * 29 + 2, 9.0)
        return

    if section in ("verse_a", "verse_b"):
        _schedule_note(events, 0, low_bass, int(base_vel * 1.08), start_s, dur_s * 0.95, slot_idx * 17, 4.0)
        for i, m in enumerate(shifted):
            roll = 0.018 + i * 0.026
            v = base_vel * (0.88 if i == 0 else (0.56 if i == len(shifted) - 1 else 0.62))
            _schedule_note(events, 0, m, int(v), start_s + roll, max(0.65, dur_s - roll - 0.08), slot_idx * 23 + i, 7.0)
        if dur_beats >= 3.5:
            _schedule_note(events, 0, bass, int(base_vel * 0.72), start_s + 2.0 * sec_per_beat, 1.2 * sec_per_beat, slot_idx * 31 + 1, 8.0)
            _schedule_note(events, 0, upper[0], int(base_vel * 0.56), start_s + 2.5 * sec_per_beat, 1.0 * sec_per_beat, slot_idx * 31 + 2, 9.0)
            if len(upper) >= 2:
                _schedule_note(events, 0, upper[1], int(base_vel * 0.52), start_s + 3.5 * sec_per_beat, 0.55 * sec_per_beat, slot_idx * 31 + 3, 9.0)
        elif dur_beats >= 1.8:
            _schedule_note(events, 0, upper[0], int(base_vel * 0.58), start_s + 1.0 * sec_per_beat, 0.85 * sec_per_beat, slot_idx * 31 + 4, 8.0)
        return

    if section in ("pre_chorus", "bridge"):
        _schedule_note(events, 0, low_bass, int(base_vel * 1.12), start_s, dur_s * 0.94, slot_idx * 13, 4.0)
        for i, m in enumerate(shifted):
            _schedule_note(events, 0, m, int(base_vel * (0.92 if i == 0 else 0.64)), start_s + i * 0.016, dur_s * 0.90, slot_idx * 17 + i, 6.0)
        if dur_beats >= 1.8:
            for k, m in enumerate(shifted[:3]):
                _schedule_note(events, 0, m, int(base_vel * 0.66), start_s + 1.0 * sec_per_beat + k * 0.012, 0.85 * sec_per_beat, slot_idx * 29 + k, 6.0)
        return

    if section == "chorus":
        _schedule_note(events, 0, low_bass, int(base_vel * 1.16), start_s, dur_s * 0.96, slot_idx * 11, 3.0)
        for i, m in enumerate(shifted):
            _schedule_note(events, 0, m, int(base_vel * (0.96 if i == 0 else (0.62 if i == len(shifted) - 1 else 0.70))), start_s + i * 0.014, dur_s * 0.92, slot_idx * 17 + i, 5.0)
        pulse_beats = [1.0, 1.5] if dur_beats <= 2.2 else [1.0, 2.0, 2.5, 3.5]
        for pi, pb in enumerate(pulse_beats):
            if pb >= dur_beats - 0.1:
                break
            is_down = (pb % 1.0 == 0.0)
            notes_hit = shifted[:3] if is_down else [upper[0]]
            for k, m in enumerate(notes_hit):
                _schedule_note(events, 0, m, int(base_vel * (0.72 if is_down else 0.56)), start_s + pb * sec_per_beat + k * 0.010, 0.68 * sec_per_beat, slot_idx * 37 + pi * 5 + k, 6.0)
        return

    _schedule_note(events, 0, low_bass, int(base_vel * 1.02), start_s, dur_s * 0.98, slot_idx * 7, 5.0)
    for i, m in enumerate(shifted):
        roll = 0.025 + i * 0.040
        _schedule_note(events, 0, m, int(base_vel * (0.84 if i == 0 else 0.56)), start_s + roll, max(0.9, dur_s - roll), slot_idx * 13 + i, 6.0)


def _schedule_ballad_drums(events: list, start_beat: float, end_beat: float, bpm: float, mode: str = "ballad"):
    sec_per_beat = 60.0 / bpm
    KICK, RIM, SNARE, CHH, CRASH, RIDE, TOM_MID, TOM_LOW = 36, 37, 38, 42, 49, 51, 45, 43

    def hit(drum_note: int, abs_b: float, vel: int, seed: int):
        if abs_b < start_beat - 0.01 or abs_b >= end_beat - 0.01:
            return
        _schedule_note(events, 9, drum_note, vel, (abs_b - start_beat) * sec_per_beat, 0.18, seed, 5.0)

    first_bar = int(max(0, math.floor(start_beat / 4.0)))
    last_bar = int(math.ceil(end_beat / 4.0))

    for bar in range(first_bar, last_bar):
        b0 = bar * 4.0
        sec = _section_for_beat(b0)

        if mode == "soft":
            # Gentle rimshot & soft kick across verse/pre/chorus
            if sec in ("verse_b", "pre_chorus", "chorus"):
                for sub in range(8):
                    hit(CHH, b0 + sub * 0.5, 30 if sub % 2 == 0 else 18, bar * 100 + sub)
                hit(KICK, b0 + 0.0, 62, bar * 100 + 20)
                hit(RIM,  b0 + 2.0, 50, bar * 100 + 21)
            continue

        if sec == "verse_b":
            for sub in range(8):
                hit(CHH, b0 + sub * 0.5, 32 if sub % 2 == 0 else 20, bar * 100 + sub)
            hit(KICK, b0 + 0.0, 58, bar * 100 + 20)
            hit(RIM,  b0 + 2.0, 46, bar * 100 + 21)
        elif sec == "pre_chorus":
            for sub in range(8):
                hit(CHH, b0 + sub * 0.5, 40 if sub % 2 == 0 else 26, bar * 100 + sub)
            hit(KICK,  b0 + 0.0, 74, bar * 100 + 30)
            hit(RIM,   b0 + 1.0, 52, bar * 100 + 31)
            hit(KICK,  b0 + 2.5, 66, bar * 100 + 32)
            hit(SNARE, b0 + 3.0, 62, bar * 100 + 33)
            if abs(b0 - 60.0) < 0.1:
                hit(SNARE,   62.0, 64, 620)
                hit(SNARE,   62.5, 70, 625)
                hit(TOM_MID, 63.0, 76, 630)
                hit(TOM_LOW, 63.5, 82, 635)
        elif sec == "chorus":
            if bar in (16, 20):
                hit(CRASH, b0 + 0.0, 50, bar * 100 + 90)
            elif bar in (18, 22):
                hit(RIDE,  b0 + 0.0, 40, bar * 100 + 91)
            for sub in range(8):
                hit(RIDE if bar >= 20 else CHH, b0 + sub * 0.5, 38 if sub % 2 == 0 else 24, bar * 100 + sub)
            hit(KICK,  b0 + 0.0, 90, bar * 100 + 40)
            hit(SNARE, b0 + 1.0, 66, bar * 100 + 41)
            hit(KICK,  b0 + 2.0, 74, bar * 100 + 42)
            hit(KICK,  b0 + 2.5, 84, bar * 100 + 43)
            hit(SNARE, b0 + 3.0, 70, bar * 100 + 44)
            if bar == 19:
                hit(SNARE,   b0 + 3.5, 62, 795)
                hit(TOM_MID, b0 + 3.75, 70, 798)
        elif sec == "bridge":
            # Dramatic Bridge drums: quiet cinematic drop on bars 44-45, then building toms into Final Chorus!
            if bar >= 46:
                for sub in range(8):
                    hit(CHH, b0 + sub * 0.5, 36 if sub % 2 == 0 else 22, bar * 100 + sub)
                hit(KICK,  b0 + 0.0, 74, bar * 100 + 50)
                hit(SNARE, b0 + 2.0, 62, bar * 100 + 51)
            if bar == 47:
                hit(SNARE,   190.0, 66, 1900)
                hit(SNARE,   190.5, 72, 1905)
                hit(TOM_MID, 191.0, 78, 1910)
                hit(TOM_LOW, 191.5, 84, 1915)
        elif sec == "outro" and bar == 52:
            hit(CRASH, 208.0, 38, 20800)
            hit(KICK,  208.0, 60, 20801)


def _schedule_smooth_cello_note(
    events: list,
    midi: int,
    vel: int,
    t_on: float,
    dur_s: float,
    fade_in_pct: float = 80.0,
    seed: int = 700,
):
    """
    Schedule a single Cello note with multi-step cosine CC11 bow-swell fade-in & smooth release.
    At fade_in_pct=70..100%, CC11 starts near 0 BEFORE noteon, completely eliminating any abrupt bow-bite click!
    """
    fade_norm = float(np.clip(fade_in_pct, 0.0, 100.0)) / 100.0
    start_cc = int(round(78.0 * (1.0 - fade_norm) + 2.0 * fade_norm))
    peak_cc = 114
    end_cc = int(round(56.0 * (1.0 - fade_norm) + 12.0 * fade_norm))

    fade_in_s = fade_norm * min(1.35, dur_s * 0.52)
    fade_out_s = min(0.55, dur_s * 0.22)

    s0 = max(0, int(round(t_on * SR)))
    # Set CC11 & gentle vibrato BEFORE noteon (priority 0 < noteon priority 2)
    events.append((s0, 0, "cc", 2, 11, start_cc))
    events.append((s0, 0, "cc", 2, 1, 6))

    # Schedule note slightly softly when fade_in is high so initial attack transient is ultra-silky
    eff_vel = int(np.clip(round(vel * (1.0 - 0.15 * fade_norm)), 42, 112))
    _schedule_note(events, 2, int(midi), eff_vel, t_on, max(0.30, dur_s * 1.04), seed, 4.0)

    # Smooth 16-step cosine CC11 bow fade-in ramp
    if fade_in_s > 0.03:
        steps = 16
        for k in range(1, steps + 1):
            u = k / float(steps)
            curve = 0.5 - 0.5 * math.cos(math.pi * u)
            cc_val = int(round(start_cc + (peak_cc - start_cc) * curve))
            sk = max(s0 + k * 8, int(round((t_on + fade_in_s * u) * SR)))
            events.append((sk, 0, "cc", 2, 11, cc_val))
    else:
        events.append((s0 + 16, 0, "cc", 2, 11, peak_cc))

    # Gentle vibrato bloom near middle of sustained note
    if dur_s >= 0.9:
        s_vib = max(s0 + 200, int(round((t_on + dur_s * 0.48) * SR)))
        events.append((s_vib, 0, "cc", 2, 1, 34))

    # Smooth 8-step bow taper before noteoff
    t_out_start = t_on + max(fade_in_s + 0.05, dur_s - fade_out_s)
    if t_out_start < t_on + dur_s:
        steps_out = 8
        for k in range(1, steps_out + 1):
            u = k / float(steps_out)
            curve = 0.5 + 0.5 * math.cos(math.pi * u)
            cc_val = int(round(end_cc + (peak_cc - end_cc) * curve))
            sk = max(s0 + 300, int(round((t_out_start + (t_on + dur_s - t_out_start) * u) * SR)))
            events.append((sk, 0, "cc", 2, 11, cc_val))


def _cello_scope_allows(abs_beat: float, scope: str) -> bool:
    sec = _section_for_beat(abs_beat)
    if scope == "intro_chorus" and sec in ("verse_a", "verse_b"):
        return False
    if scope == "chorus_only" and sec != "chorus":
        return False
    return True


def _schedule_cello_solo(
    events: list,
    cello_solo: list[dict],
    chords: list[dict],
    start_beat: float,
    end_beat: float,
    bpm: float,
    scope: str = "all",
    cello_style: str = "pad_long",
    fade_in_pct: float = 80.0,
):
    sec_per_beat = 60.0 / bpm

    if cello_style == "pad_long":
        # Ultra-clean, zero-clash sustained consonant root/5th Cello (1 long note per bar/chord!)
        # For Intro (beats 0..16), merge bar 4 (12..16) into a single pure G2-equivalent consonant note,
        # and use pure root/5th notes (C3 -> Eb3 -> C3 -> G2 in original C minor, auto-transposed via chord bass!)
        intro_chords = [ch for ch in chords if float(ch["beat"]) < 16.0]
        intro_handled_b12 = False

        for idx, ch in enumerate(chords):
            b = float(ch["beat"])
            c_dur = float(ch["dur"])
            if b < start_beat - 0.01 or b >= end_beat - 0.01:
                continue
            if not _cello_scope_allows(b, scope):
                continue
            midis = [int(m) for m in ch["midis"]]
            if not midis:
                continue

            # In Intro bar 4 (beats 12..16: Dm7b5 + G7), play 1 single clean resolving 5th/root note across beats 12..16
            if b >= 12.0 and b < 16.0 and len(intro_chords) >= 4:
                if intro_handled_b12:
                    continue
                intro_handled_b12 = True
                # Use the last intro chord's root (G in C minor) in warm G2 register (MIDI 43)
                last_root = int(intro_chords[-1]["midis"][0])
                note_m = last_root
                while note_m < 41:
                    note_m += 12
                while note_m > 52:
                    note_m -= 12
                dur_use = min(end_beat - b, 4.0)
                t_on = (b - start_beat) * sec_per_beat
                _schedule_smooth_cello_note(events, note_m, 84, t_on, dur_use * sec_per_beat, fade_in_pct=fade_in_pct, seed=700 + idx)
                continue

            # For Intro bars 1..3: pick the pure consonant root or 5th in warm C3..Eb3 range (MIDI 43..51)
            if b < 12.0:
                root = midis[0]
                fifth = midis[1] if len(midis) > 1 else root + 7
                # Bar 1 (Cm9): root C3; Bar 2 (Abmaj7): 5th Eb3; Bar 3 (Fm9): 5th C3 (super smooth C3 -> Eb3 -> C3 -> G2!)
                target = root if b < 4.0 else fifth
                note_m = target
                while note_m < 45:
                    note_m += 12
                while note_m > 52:
                    note_m -= 12
                t_on = (b - start_beat) * sec_per_beat
                _schedule_smooth_cello_note(events, note_m, 84, t_on, min(c_dur, end_beat - b) * sec_per_beat, fade_in_pct=fade_in_pct, seed=700 + idx)
                continue

            # Verse / Pre-Chorus / Chorus / Outro: 1 pure consonant root note per chord in warm Cello register (F2..Eb3)
            note_m = midis[0]
            while note_m < 40:
                note_m += 12
            while note_m > 52:
                note_m -= 12
            sec = _section_for_beat(b)
            vel = 80 if sec in ("verse_a", "verse_b", "outro") else (90 if sec == "pre_chorus" else 96)
            t_on = (b - start_beat) * sec_per_beat
            _schedule_smooth_cello_note(events, note_m, vel, t_on, min(c_dur, end_beat - b) * sec_per_beat, fade_in_pct=fade_in_pct, seed=700 + idx)
        return

    # "melody" style: original 58-note expressive Solo Cello melody, now ALSO using the user's smooth fadeIn slider!
    for idx, item in enumerate(cello_solo or []):
        b = float(item["beat"])
        if b < start_beat - 0.01 or b >= end_beat - 0.01:
            continue
        if not _cello_scope_allows(b, scope):
            continue
        t_on = (b - start_beat) * sec_per_beat
        dur_s = float(item["dur"]) * sec_per_beat
        vel = int(np.clip(float(item.get("vel", 90)), 48, 110))
        _schedule_smooth_cello_note(events, int(item["midi"]), vel, t_on, dur_s, fade_in_pct=fade_in_pct, seed=700 + idx)


def collect_range_events(
    chords: list[dict],
    melody: list[dict],
    start_beat: float,
    end_beat: float,
    bpm: float = 64.0,
    style: str = "full_band",
    melody_enabled: bool = True,
    piano_lead: list[dict] | None = None,
    cello_solo: list[dict] | None = None,
    lead_instrument: str = "warm_piano",
    mixer: dict[str, Any] | None = None,
    ignore_mute_for_export: bool = False,
) -> tuple[list[tuple[int, int, str, int, int, int]], int]:
    mx = merge_mixer(mixer, style=style, melody_enabled=melody_enabled, lead_instrument=lead_instrument)
    sec_per_beat = 60.0 / bpm
    total_s = max(1.2, (end_beat - start_beat) * sec_per_beat + 3.2)
    total_samples = int(total_s * SR)
    events: list[tuple[int, int, str, int, int, int]] = []

    def is_on(name: str) -> bool:
        if ignore_mute_for_export:
            return True
        return _track_is_audible(mx, name)

    piano_on = is_on("piano")
    cello_on = is_on("cello")
    strings_on = is_on("strings")
    guitar_on = is_on("guitar")
    bass_on = is_on("bass")
    drums_on = is_on("drums")
    melody_on = is_on("melody")

    cello_items = [
        item for item in (cello_solo or [])
        if float(item["beat"]) >= start_beat - 0.01 and float(item["beat"]) < end_beat - 0.01
    ]
    piano_oct = int(mx["piano"].get("octave", 0))

    for idx, ch in enumerate(chords):
        b = float(ch["beat"])
        if b < start_beat - 0.01 or b >= end_beat - 0.01:
            continue
        midis = [int(m) for m in ch["midis"]]
        if not midis:
            continue
        c_dur = float(ch["dur"])
        start_s = (b - start_beat) * sec_per_beat
        dur_s = c_dur * sec_per_beat
        base_vel = float(np.clip(float(ch.get("vel", 74)) / 127.0, 0.25, 1.0)) * 104.0
        sec = _section_for_beat(b)
        bass = midis[0]
        bass_low = bass - 12 if bass >= 43 else bass
        cello_bass = bass if 36 <= bass <= 52 else (bass - 12 if bass > 52 else bass + 12)
        upper = midis[1:] if len(midis) > 1 else [midis[0] + 12]

        if piano_on:
            _schedule_cinematic_piano(events, midis, start_s, c_dur, bpm, base_vel, sec, idx, octave_shift=piano_oct)

        if guitar_on:
            if sec in ("intro", "verse_a", "verse_b", "outro"):
                _schedule_guitar_track(events, midis, start_s, c_dur, bpm, base_vel * 0.88, "pick", idx)
            else:
                _schedule_guitar_track(events, midis, start_s, c_dur, bpm, base_vel * 0.94, "strum", idx)

        if strings_on:
            if sec == "intro" and b >= 8.0:
                for frac, expr in [(0.0, 44), (0.55, 76), (0.95, 62)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 3, 11, expr))
                for j, sm in enumerate(upper[:2]):
                    _schedule_note(events, 3, _warm_string_note(sm), int(base_vel * 0.58), start_s + 0.08, dur_s * 0.95, idx * 5 + j, 5.0)
            elif sec == "verse_b":
                for frac, expr in [(0.0, 48), (0.5, 76), (0.92, 62)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 3, 11, expr))
                for j, sm in enumerate(upper[:2]):
                    _schedule_note(events, 3, _warm_string_note(sm), int(base_vel * 0.62), start_s + 0.05, dur_s * 0.94, idx * 7 + j, 5.0)
            elif sec in ("pre_chorus", "bridge"):
                swell_top = 104 if (b >= 58.0 or b >= 104.0) else 88
                for frac, expr in [(0.0, 62), (0.45, swell_top), (0.95, swell_top - 10)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 3, 11, expr))
                for j, sm in enumerate(upper[:3]):
                    _schedule_note(events, 3, _warm_string_note(sm), int(base_vel * 0.72), start_s + 0.03, dur_s * 0.96, idx * 7 + j, 4.0)
            elif sec == "chorus":
                for frac, expr in [(0.0, 74), (0.42, 106), (0.92, 86)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 3, 11, expr))
                for j, sm in enumerate(upper[:3]):
                    _schedule_note(events, 3, _warm_string_note(sm), int(base_vel * 0.80), start_s + 0.02, dur_s * 0.98, idx * 9 + j, 4.0)
                viola_note = _warm_string_note(upper[0])
                for frac, expr in [(0.0, 56), (0.45, 86), (0.9, 64)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 7, 11, expr))
                _schedule_note(events, 7, viola_note, int(base_vel * 0.70), start_s + 0.12 * sec_per_beat, max(0.6, dur_s * 0.88), idx * 13, 5.0)
            elif sec == "outro":
                for frac, expr in [(0.0, 52), (0.45, 68), (0.95, 30)]:
                    events.append((max(0, int((start_s + dur_s * frac) * SR)), 0, "cc", 3, 11, expr))
                for j, sm in enumerate(upper[:2]):
                    _schedule_note(events, 3, _warm_string_note(sm), int(base_vel * 0.54), start_s + 0.06, dur_s * 0.96, idx * 5 + j, 5.0)

        if bass_on:
            if sec == "verse_b":
                _schedule_note(events, 6, bass_low, int(base_vel * 0.86), start_s, dur_s * 0.92, idx, 4.0)
            elif sec in ("pre_chorus", "bridge"):
                _schedule_note(events, 6, bass_low, int(base_vel * 0.96), start_s, max(0.4, dur_s * 0.76), idx * 2, 4.0)
                if c_dur >= 1.8:
                    _schedule_note(events, 6, bass_low, int(base_vel * 0.82), start_s + 1.5 * sec_per_beat, 0.45 * sec_per_beat, idx * 2 + 1, 5.0)
            elif sec == "chorus":
                _schedule_note(events, 6, bass_low, int(base_vel * 1.05), start_s, max(0.45, min(dur_s, 1.48 * sec_per_beat)), idx * 3, 3.0)
                if c_dur >= 1.8:
                    _schedule_note(events, 6, bass_low, int(base_vel * 0.86), start_s + 1.5 * sec_per_beat, 0.48 * sec_per_beat, idx * 3 + 1, 4.0)
                if c_dur >= 3.5:
                    _schedule_note(events, 6, bass_low, int(base_vel * 0.94), start_s + 2.0 * sec_per_beat, 1.45 * sec_per_beat, idx * 3 + 2, 4.0)

        if cello_on and str(mx["cello"].get("style", "pad_long")) != "pad_long":
            slot_has_cello = any(float(ci["beat"]) >= b - 0.1 and float(ci["beat"]) < b + c_dur - 0.1 for ci in cello_items)
            if not slot_has_cello and _cello_scope_allows(b, str(mx["cello"].get("scope", "all"))):
                _schedule_smooth_cello_note(
                    events,
                    cello_bass,
                    int(base_vel * 0.86),
                    start_s + 0.02,
                    dur_s * 0.94,
                    fade_in_pct=float(mx["cello"].get("fadeIn", 80)),
                    seed=idx,
                )

    if drums_on:
        _schedule_ballad_drums(events, start_beat, end_beat, bpm, mode=str(mx["drums"].get("mode", "ballad")))

    if cello_on:
        _schedule_cello_solo(
            events,
            cello_items,
            chords,
            start_beat,
            end_beat,
            bpm,
            scope=str(mx["cello"].get("scope", "all")),
            cello_style=str(mx["cello"].get("style", "pad_long")),
            fade_in_pct=float(mx["cello"].get("fadeIn", 80)),
        )

    if piano_on:
        lead_items = [it for it in (piano_lead or []) if float(it["beat"]) >= start_beat - 0.01 and float(it["beat"]) < end_beat - 0.01]
        if lead_items:
            for ch in chords:
                b = float(ch["beat"])
                if b >= start_beat - 0.01 and b < end_beat - 0.01:
                    _schedule_pedal(events, 1, (b - start_beat) * sec_per_beat, float(ch["dur"]) * sec_per_beat, depth=118)
            for idx, item in enumerate(lead_items):
                t_on = (float(item["beat"]) - start_beat) * sec_per_beat
                dur_s = float(item["dur"]) * sec_per_beat
                v = int(np.clip(float(item.get("vel", 66)) * 0.90, 48, 84))
                _schedule_note(events, 1, int(item["midi"]) + piano_oct * 12, v, t_on, max(0.35, dur_s * 1.15), 500 + idx, 5.0)

    if melody_on and melody:
        lead_key = str(mx["melody"].get("instrument", "warm_piano"))
        inst = INSTRUMENT_PRESETS.get(lead_key, INSTRUMENT_PRESETS["warm_piano"])
        vel_boost = float(inst["vel_boost"])
        use_pedal = bool(inst.get("pedal", True))
        if use_pedal:
            for ch in chords:
                b = float(ch["beat"])
                if b >= start_beat - 0.01 and b < end_beat - 0.01:
                    _schedule_pedal(events, 5, (b - start_beat) * sec_per_beat, float(ch["dur"]) * sec_per_beat, depth=114)
        for idx, item in enumerate(melody):
            b = float(item["beat"])
            if b < start_beat - 0.01 or b >= end_beat - 0.01:
                continue
            t_on = (b - start_beat) * sec_per_beat
            dur_s = float(item["dur"]) * sec_per_beat
            phrase_mult = 1.04 if float(item["dur"]) >= 0.75 else 0.94
            v = int(np.clip(float(item.get("vel", 80)) * vel_boost * phrase_mult, 46, 104))
            legato = 1.12 if not use_pedal else 1.08
            if not use_pedal:
                es0 = max(0, int(t_on * SR))
                es1 = max(es0 + 100, int((t_on + dur_s * 0.45) * SR))
                events.append((es0, 0, "cc", 5, 11, 80))
                events.append((es1, 0, "cc", 5, 11, 114))
            _schedule_note(events, 5, int(item["midi"]), v, t_on, max(0.24, dur_s * legato), 900 + idx, 7.0)

    # Apply per-section ON/OFF & volume scaling across all MIDI channels!
    ch_to_track = {0: "piano", 1: "piano", 2: "cello", 3: "strings", 4: "guitar", 5: "melody", 6: "bass", 7: "strings", 9: "drums"}
    shaped_events: list[tuple[int, int, str, int, int, int]] = []
    for ev in events:
        s_idx, prio, kind, ch, a1, a2 = ev
        t_name = ch_to_track.get(ch)
        if kind == "noteon" and t_name and t_name in mx:
            abs_b = start_beat + (s_idx / float(SR)) / sec_per_beat
            g = _section_gain_for_beat(mx[t_name], abs_b)
            if g <= 0.001:
                continue
            if abs(g - 1.0) > 0.01:
                a2 = int(np.clip(round(a2 * g), 10, 126))
        shaped_events.append((s_idx, prio, kind, ch, a1, a2))

    return shaped_events, total_samples


def render_range_buffer(
    chords: list[dict],
    melody: list[dict],
    start_beat: float,
    end_beat: float,
    bpm: float = 64.0,
    style: str = "full_band",
    melody_enabled: bool = True,
    piano_lead: list[dict] | None = None,
    cello_solo: list[dict] | None = None,
    lead_instrument: str = "warm_piano",
    mixer: dict[str, Any] | None = None,
    only_channels: set[int] | None = None,
    normalize: bool = True,
) -> np.ndarray:
    mx = merge_mixer(mixer, style=style, melody_enabled=melody_enabled, lead_instrument=lead_instrument)
    events, total_samples = collect_range_events(
        chords=chords,
        melody=melody,
        start_beat=start_beat,
        end_beat=end_beat,
        bpm=bpm,
        style=style,
        melody_enabled=melody_enabled,
        piano_lead=piano_lead,
        cello_solo=cello_solo,
        lead_instrument=lead_instrument,
        mixer=mx,
    )
    buf = get_engine().render_events(
        events,
        total_samples,
        mixer=mx,
        only_channels=only_channels,
        normalize=False,
        apply_eq=(only_channels is None),
    )

    if only_channels is None:
        # Layer Autumn Rain Ambience (with per-section ON/OFF & smooth crossfade!)
        if _track_is_audible(mx, "rain"):
            buf = buf + render_autumn_rain(
                total_samples,
                float(mx["rain"].get("volume", 35)),
                start_beat=start_beat,
                bpm=bpm,
                sections_cfg=mx["rain"].get("sections"),
            )
        # Layer User-Injected Custom Audio Track (with per-section ON/OFF & smooth crossfade!)
        if _track_is_audible(mx, "custom") and mx["custom"].get("filename"):
            buf = buf + render_custom_audio_track(total_samples, mx["custom"], start_beat, bpm)

    if normalize:
        buf = _soft_master_normalize(buf, target_peak=0.88)
    return buf


def save_wav(buf: np.ndarray, out_wav: Path):
    pcm = np.round(np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def _play_buffer(buf: np.ndarray) -> float:
    global _SLOT
    pcm = np.round(np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    with _PLAY_LOCK:
        winsound.PlaySound(None, winsound.SND_PURGE)
        _SLOT = 1 - _SLOT
        out_path = HERE / f"_live_preview_{_SLOT}.wav"
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm.tobytes())
        winsound.PlaySound(str(out_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    return round(len(buf) / SR, 3)


def stop():
    with _PLAY_LOCK:
        winsound.PlaySound(None, winsound.SND_PURGE)


def play_note(midi: int, dur_s: float = 1.6, vel: float = 0.84, instrument: str = "warm_piano", mixer: dict | None = None) -> float:
    mx = merge_mixer(mixer, lead_instrument=instrument)
    mx["melody"]["instrument"] = instrument
    inst = INSTRUMENT_PRESETS.get(instrument, INSTRUMENT_PRESETS["warm_piano"])
    total_samples = int((dur_s + 1.4) * SR)
    v = int(np.clip(vel * 108.0 * float(inst["vel_boost"]), 36, 118))
    events = [
        (0, 0, "cc", 5, 64, 120 if inst.get("pedal", True) else 0),
        (0, 2, "noteon", 5, int(midi), v),
        (int(dur_s * SR), 1, "noteoff", 5, int(midi), 0),
        (int((dur_s + 0.5) * SR), 0, "cc", 5, 64, 0),
    ]
    buf = get_engine().render_events(events, total_samples, mixer=mx)
    return _play_buffer(buf)


def play_chord(
    midis: list[int],
    bpm: float = 64.0,
    dur_beats: float = 3.0,
    vel: float = 0.78,
    style: str = "full_band",
    lead_instrument: str = "warm_piano",
    mixer: dict[str, Any] | None = None,
) -> float:
    mx = merge_mixer(mixer, style=style, lead_instrument=lead_instrument)
    fake_chords = [{"beat": 32.0, "dur": dur_beats, "vel": int(vel * 127), "midis": midis}]
    buf = render_range_buffer(
        chords=fake_chords,
        melody=[],
        start_beat=32.0,
        end_beat=32.0 + dur_beats,
        bpm=bpm,
        style=style,
        melody_enabled=False,
        mixer=mx,
    )
    return _play_buffer(buf)


def play_range(
    chords: list[dict],
    melody: list[dict],
    start_beat: float,
    end_beat: float,
    bpm: float = 64.0,
    style: str = "full_band",
    melody_enabled: bool = True,
    piano_lead: list[dict] | None = None,
    cello_solo: list[dict] | None = None,
    lead_instrument: str = "warm_piano",
    mixer: dict[str, Any] | None = None,
) -> float:
    buf = render_range_buffer(
        chords=chords,
        melody=melody,
        start_beat=start_beat,
        end_beat=end_beat,
        bpm=bpm,
        style=style,
        melody_enabled=melody_enabled,
        piano_lead=piano_lead,
        cello_solo=cello_solo,
        lead_instrument=lead_instrument,
        mixer=mixer,
    )
    return _play_buffer(buf)
