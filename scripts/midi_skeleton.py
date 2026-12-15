"""
Co-Production MIDI Skeleton & Warm Audio Preview Engine (Workflows 2 & 3).
- Pure Python Standard MIDI (SMF Type 1) writer — zero extra dependencies.
- Renders warm stereo acoustic piano + cello/strings WAV preview directly from a song spec JSON,
  ready to:
    1) Listen together & tweak chord progressions / melodies note-by-note;
    2) Import `.mid` into REAPER / OpenUTAU / ACE Studio / Synthesizer V;
    3) Feed the rendered `.wav` into `acestep_co_produce.py --mode a2a` for full-band orchestration!
"""
import argparse
import json
import struct
import wave
from pathlib import Path

import numpy as np


NOTE_NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_to_midi(n) -> int:
    if isinstance(n, int):
        return n
    s = str(n).strip()
    letter = s[0].upper()
    idx = 1
    acc = 0
    if idx < len(s) and s[idx] in ("#", "b"):
        acc = 1 if s[idx] == "#" else -1
        idx += 1
    octave = int(s[idx:])
    return (octave + 1) * 12 + NOTE_NAMES[letter] + acc


def midi_to_freq(m: int) -> float:
    return 440.0 * (2.0 ** ((m - 69) / 12.0))


def _vlq(val: int) -> bytes:
    buf = [val & 0x7F]
    val >>= 7
    while val:
        buf.append((val & 0x7F) | 0x80)
        val >>= 7
    return bytes(reversed(buf))


def _midi_track_chunk(events: list[tuple[int, bytes]]) -> bytes:
    events.sort(key=lambda e: e[0])
    body = bytearray()
    prev = 0
    for tick, msg in events:
        delta = max(0, tick - prev)
        body.extend(_vlq(delta))
        body.extend(msg)
        prev = tick
    body.extend(b"\x00\xFF\x2F\x00")
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def write_midi(spec: dict, out_mid: Path, ppq: int = 480):
    bpm = float(spec.get("bpm", 64))
    us_per_beat = int(round(60_000_000 / bpm))
    tracks_bytes = []

    # Track 0: tempo & title
    t0 = [
        (0, b"\xFF\x51\x03" + us_per_beat.to_bytes(3, "big")),
        (0, b"\xFF\x58\x04\x04\x02\x18\x08"),
    ]
    tracks_bytes.append(_midi_track_chunk(t0))

    # Track 1: Melody (Channel 0, Acoustic Grand / Vocal Guide)
    mel_events = [(0, b"\xC0\x00")]
    for item in spec.get("melody", []):
        if item.get("note") in (None, "R", "rest"):
            continue
        m = note_to_midi(item["note"])
        start = int(round(item["beat"] * ppq))
        dur = max(1, int(round(item["dur"] * ppq)))
        vel = int(item.get("vel", 92))
        if item.get("lyric"):
            ly = str(item["lyric"]).encode("utf-8")
            mel_events.append((start, b"\xFF\x05" + _vlq(len(ly)) + ly))
        mel_events.append((start, bytes([0x90, m, vel])))
        mel_events.append((start + dur, bytes([0x80, m, 0])))
    tracks_bytes.append(_midi_track_chunk(mel_events))

    # Track 2: Piano Chords (Channel 1)
    ch_events = [(0, b"\xC1\x00")]
    for item in spec.get("chords", []):
        start = int(round(item["beat"] * ppq))
        dur = max(1, int(round(item["dur"] * ppq)))
        vel = int(item.get("vel", 68))
        for n in item.get("notes", []):
            m = note_to_midi(n)
            ch_events.append((start, bytes([0x91, m, vel])))
            ch_events.append((start + dur, bytes([0x81, m, 0])))
    tracks_bytes.append(_midi_track_chunk(ch_events))

    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks_bytes), ppq)
    out_mid.parent.mkdir(parents=True, exist_ok=True)
    out_mid.write_bytes(header + b"".join(tracks_bytes))


def _synth_piano_note(freq: float, dur_s: float, vel: float, sr: int = 44100) -> np.ndarray:
    tail_s = min(1.8, dur_s + 0.9)
    n = int((dur_s + tail_s) * sr)
    t = np.arange(n, dtype=np.float64) / sr
    # Warm acoustic piano harmonic series with slight inharmonicity
    sig = (
        1.00 * np.sin(2 * np.pi * freq * t)
        + 0.42 * np.sin(2 * np.pi * 2.0005 * freq * t) * np.exp(-t * 1.4)
        + 0.16 * np.sin(2 * np.pi * 3.0015 * freq * t) * np.exp(-t * 2.5)
        + 0.06 * np.sin(2 * np.pi * 4.003 * freq * t) * np.exp(-t * 4.0)
    )
    attack = np.minimum(1.0, t / 0.012)
    decay = np.exp(-t / max(0.55, dur_s * 0.85))
    rel_mask = t > dur_s
    decay[rel_mask] *= np.exp(-(t[rel_mask] - dur_s) / 0.35)
    return (sig * attack * decay * vel * 0.16).astype(np.float32)


def _synth_melody_note(freq: float, dur_s: float, vel: float, sr: int = 44100) -> np.ndarray:
    tail_s = 0.25
    n = int((dur_s + tail_s) * sr)
    t = np.arange(n, dtype=np.float64) / sr
    # Soft vocal-like flute/cello guide with subtle natural vibrato after 0.25s
    vib = 0.004 * np.clip((t - 0.25) / 0.4, 0.0, 1.0) * np.sin(2 * np.pi * 5.2 * t)
    phase = 2 * np.pi * freq * np.cumsum(1.0 + vib) / sr
    sig = 0.85 * np.sin(phase) + 0.28 * np.sin(2 * phase) + 0.08 * np.sin(3 * phase)
    attack = np.minimum(1.0, t / 0.06)
    release = np.ones_like(t)
    rel_mask = t > dur_s
    release[rel_mask] = np.exp(-(t[rel_mask] - dur_s) / 0.09)
    return (sig * attack * release * vel * 0.22).astype(np.float32)


def render_wav(spec: dict, out_wav: Path, sr: int = 44100):
    bpm = float(spec.get("bpm", 64))
    sec_per_beat = 60.0 / bpm
    max_beat = 4.0
    for seq in (spec.get("melody", []), spec.get("chords", [])):
        for it in seq:
            max_beat = max(max_beat, it["beat"] + it["dur"])
    total_s = max_beat * sec_per_beat + 3.0
    buf = np.zeros((int(total_s * sr), 2), dtype=np.float32)

    for item in spec.get("chords", []):
        t0 = int(item["beat"] * sec_per_beat * sr)
        dur_s = item["dur"] * sec_per_beat
        vel = float(item.get("vel", 68)) / 127.0
        for idx, n_name in enumerate(item.get("notes", [])):
            # Slight natural piano arpeggio roll (18ms per finger)
            onset = t0 + int(idx * 0.018 * sr)
            w = _synth_piano_note(midi_to_freq(note_to_midi(n_name)), dur_s, vel, sr)
            end = min(len(buf), onset + len(w))
            pan = 0.42 + 0.16 * (idx / max(1, len(item["notes"]) - 1))
            buf[onset:end, 0] += w[: end - onset] * (1.0 - pan)
            buf[onset:end, 1] += w[: end - onset] * pan

    for item in spec.get("melody", []):
        if item.get("note") in (None, "R", "rest"):
            continue
        onset = int(item["beat"] * sec_per_beat * sr)
        dur_s = item["dur"] * sec_per_beat
        vel = float(item.get("vel", 92)) / 127.0
        w = _synth_melody_note(midi_to_freq(note_to_midi(item["note"])), dur_s, vel, sr)
        end = min(len(buf), onset + len(w))
        buf[onset:end, 0] += w[: end - onset] * 0.5
        buf[onset:end, 1] += w[: end - onset] * 0.5

    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        buf = buf * (0.85 / peak)
    pcm = np.round(np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def main():
    p = argparse.ArgumentParser(description="Write MIDI skeleton (.mid) and warm audio preview (.wav) from JSON spec")
    p.add_argument("--spec", required=True, help="Input song skeleton JSON path")
    p.add_argument("--out-prefix", required=True, help="Output path prefix (writes .mid and .wav)")
    args = p.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    pref = Path(args.out_prefix)
    mid_path = pref.with_suffix(".mid")
    wav_path = pref.with_suffix(".wav")
    write_midi(spec, mid_path)
    render_wav(spec, wav_path)
    print(f"[OK] Wrote MIDI: {mid_path} & Preview WAV: {wav_path}")


if __name__ == "__main__":
    main()
