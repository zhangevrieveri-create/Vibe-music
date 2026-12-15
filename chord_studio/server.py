"""
V4 Complete Interactive Producer Mixer & Custom Audio Injection Studio Server.
Serves the interactive studio UI backed by FluidSynth 2.6.4 + 1.2GB Yamaha C5 Grand Piano
+ Studio Orchestra SoundFonts, handles custom local audio upload/injection, real-time mixer playback,
and exports multitrack WAV stems, MIDI, and REAPER/OpenUTAU originality proof bundles.
"""
from __future__ import annotations

import base64
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audio_player  # noqa: E402
import song_preset  # noqa: E402

HOST = "127.0.0.1"
PORT = 8765


class StudioHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: dict, status: int = 200):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, path: Path):
        raw = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path).path
        if parsed in ("/", "/index.html"):
            self._send_html(HERE / "index.html")
            return
        if parsed == "/api/preset":
            self._send_json(song_preset.get_default_preset())
            return
        if parsed == "/api/engine":
            self._send_json(audio_player.get_engine_info())
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        parsed = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            payload = {}

        if parsed == "/api/import-project":
            try:
                fname = str(payload.get("filename", "project.json"))
                content = str(payload.get("content", ""))
                ext = Path(fname).suffix.lower()
                base_preset = song_preset.get_default_preset()

                if ext == ".json":
                    data = json.loads(content)
                    merged = {**base_preset, **data}
                    if not merged.get("chord_library"):
                        merged["chord_library"] = base_preset["chord_library"]
                    self._send_json({"ok": True, "format": "json", "preset": merged, "mixer": data.get("mixer")})
                    return

                if ext in (".rpp", ".rps"):
                    import re
                    bpm_m = re.search(r"TEMPO\s+([0-9]+(?:\.[0-9]+)?)", content)
                    parsed_bpm = float(bpm_m.group(1)) if bpm_m else float(base_preset.get("bpm", 64))
                    markers = re.findall(r'MARKER\s+\d+\s+([0-9.]+)\s+"([^"]+)"', content)
                    tracks = re.findall(r'NAME\s+"([^"]+)"', content)
                    proj_title = Path(fname).stem.replace("_专业14轨编曲工程", "").replace("_REAPER多轨纯音乐工程", "") or "导入的REAPER工程"

                    # Try to locate companion full JSON project in studio projects/exports
                    studio_root = HERE.parent
                    companion = None
                    for search_dir in (studio_root / "exports", studio_root / "projects"):
                        if search_dir.exists():
                            for jf in search_dir.rglob("*.json"):
                                if proj_title[:3] in jf.name or "完整工程数据" in jf.name:
                                    try:
                                        jd = json.loads(jf.read_text(encoding="utf-8"))
                                        if isinstance(jd, dict) and "chords" in jd:
                                            companion = jd
                                            break
                                    except Exception:
                                        pass
                        if companion:
                            break

                    merged = {**base_preset, **(companion or {})}
                    merged["title"] = proj_title
                    merged["bpm"] = round(parsed_bpm, 1)
                    merged["chord_library"] = base_preset["chord_library"]
                    self._send_json({
                        "ok": True,
                        "format": "rpp",
                        "preset": merged,
                        "mixer": (companion or {}).get("mixer"),
                        "meta": {
                            "markers": len(markers),
                            "tracks": len(tracks),
                            "bpm": round(parsed_bpm, 1),
                            "matchedCompanionJson": companion is not None,
                        },
                    })
                    return

                self._send_json({"ok": False, "error": "仅支持导入 .rpp / .rps 或 .json 工程文件"}, status=400)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if parsed == "/api/upload-audio":
            try:
                fname = str(payload.get("filename", "custom.wav"))
                b64 = str(payload.get("dataBase64", ""))
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                raw_bytes = base64.b64decode(b64)
                res = audio_player.save_uploaded_custom_audio(fname, raw_bytes)
                self._send_json(res)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if parsed == "/api/export":
            try:
                result = song_preset.export_project(payload)
                self._send_json(result)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if parsed == "/api/play-note":
            dur = audio_player.play_note(
                int(payload.get("midi", 60)),
                float(payload.get("dur", 1.6)),
                float(payload.get("vel", 0.84)),
                str(payload.get("instrument", "warm_piano")),
                payload.get("mixer"),
            )
            self._send_json({"ok": True, "duration": dur})
            return

        if parsed == "/api/play-chord":
            dur = audio_player.play_chord(
                [int(m) for m in payload.get("midis", [])],
                float(payload.get("bpm", 64)),
                float(payload.get("durBeats", 3.0)),
                float(payload.get("vel", 0.78)),
                str(payload.get("style", "full_band")),
                str(payload.get("leadInstrument", "warm_piano")),
                payload.get("mixer"),
            )
            self._send_json({"ok": True, "duration": dur})
            return

        if parsed == "/api/play-range":
            dur = audio_player.play_range(
                payload.get("chords", []),
                payload.get("melody", []),
                float(payload.get("startBeat", 0.0)),
                float(payload.get("endBeat", 136.0)),
                float(payload.get("bpm", 64)),
                str(payload.get("style", "full_band")),
                bool(payload.get("melodyEnabled", True)),
                payload.get("pianoLead", []),
                payload.get("celloSolo", []),
                str(payload.get("leadInstrument", "warm_piano")),
                payload.get("mixer"),
            )
            self._send_json({"ok": True, "duration": dur})
            return

        if parsed == "/api/stop":
            audio_player.stop()
            self._send_json({"ok": True})
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, fmt, *args):
        print(f"[ChordStudio] {self.address_string()} - {fmt % args}", flush=True)


def main():
    import threading
    import webbrowser

    info = audio_player.get_engine_info()
    print(f"[ChordStudio] Audio Engine: {info['engine']} (ready={info['ready']})", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), StudioHandler)
    url = f"http://{HOST}:{PORT}"
    print(f"Maple Chord Studio running at {url}", flush=True)
    if "--open" in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
