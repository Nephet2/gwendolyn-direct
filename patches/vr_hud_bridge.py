"""Localhost-only JSON bridge (127.0.0.1:18789) for the Quest VR Control HUD.

Exposes live Gwendolyn state (Dual-Voice mode, Narration Density, Scenario Pack,
Breeze voice, recent transcript) and lets the VR HUD trigger mic/voice/mode
controls safely on Tkinter's main thread.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 18789


def start_bridge(app: Any, save_config: Any) -> ThreadingHTTPServer | None:
    """Start the background Gwendolyn VR HUD bridge on 127.0.0.1:18789."""
    if getattr(app, "_vr_hud_bridge_server", None) is not None:
        return app._vr_hud_bridge_server

    def _snapshot() -> dict[str, Any]:
        cfg = getattr(app, "cfg", None) or {}
        core = getattr(app, "core", None)
        history = list(getattr(core, "history", None) or [])
        recent = []
        for msg in history[-8:]:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "")
            content = str(msg.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                recent.append({"role": role, "text": content[:260]})
        listening = False
        va = getattr(app, "voice_activation", None)
        if va is not None:
            listening = bool(getattr(va, "armed", False) or getattr(va, "active", False))
        breeze_voice = "eleanor"
        try:
            import pocket_voice_options as _pvo
            breeze_voice = _pvo.selected_breeze_voice()
        except Exception:
            pass
        return {
            "ok": True,
            "state": str(getattr(core, "current_state", "READY") or "READY"),
            "listening": listening,
            "dual_voice_mode": str(cfg.get("dual_voice_mode", "Alternate + Bounce")),
            "narration_density": str(cfg.get("narration_density", "High")),
            "scenario": str(cfg.get("director_scenario", "none") or "none"),
            "breeze_voice": breeze_voice,
            "recent": recent[-5:],
        }

    def _run_action(payload: dict[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action") or "").strip()
        value = payload.get("value")
        done = threading.Event()
        result: dict[str, Any] = {"ok": True, "action": action}

        def _on_tk() -> None:
            try:
                core = getattr(app, "core", None)
                if action == "start_listening":
                    fn = getattr(app, "_voice_start_listening", None)
                    if callable(fn):
                        fn()
                elif action == "pause_listening":
                    va = getattr(app, "voice_activation", None)
                    if va is not None and hasattr(va, "disarm"):
                        va.disarm()
                elif action == "interrupt_speech":
                    if core is not None and hasattr(core, "invalidate_voice"):
                        core.invalidate_voice("VR HUD interrupt")
                elif action == "dual_voice_mode":
                    import dual_voice as _dv
                    chosen = _dv.normalize_mode(value)
                    for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
                        if isinstance(c, dict):
                            c["dual_voice_mode"] = chosen
                    if callable(save_config):
                        save_config(app.cfg)
                    result["value"] = chosen
                elif action == "dual_voice_cast":
                    import dual_voice as _dv
                    import pocket_voice_options as _pvo
                    cast_data = json.loads(value) if isinstance(value, str) else (value if isinstance(value, dict) else {})
                    if isinstance(cast_data, dict):
                        if "dual_voice_mode" in cast_data:
                            cast_data["dual_voice_mode"] = _dv.normalize_mode(cast_data["dual_voice_mode"])
                        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
                            if isinstance(c, dict):
                                for ck in ("dual_voice_mode", "dual_voice_slot1", "dual_voice_slot2", "dual_voice_voice1", "dual_voice_voice2"):
                                    if ck in cast_data and cast_data[ck]:
                                        c[ck] = cast_data[ck]
                        _dv.sync_voices_from_cfg(getattr(app, "cfg", None))
                        v1 = str(cast_data.get("dual_voice_voice1") or "").strip().lower()
                        if v1 in _pvo.BREEZE_VOICES:
                            _pvo.remember_breeze_voice(v1)
                            for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
                                if isinstance(c, dict):
                                    _pvo.apply_breeze_voice(c, v1)
                        if callable(save_config):
                            save_config(app.cfg)
                        result["value"] = cast_data
                elif action == "narration_density":
                    import narration_density as _nd
                    chosen = _nd.normalize_level(value)
                    for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
                        if isinstance(c, dict):
                            _nd.apply_density(c, None, chosen)
                    v = int(_nd.DENSITY_PRESETS[chosen]["verbosity"])
                    for p in (getattr(app, "profile", None), getattr(core, "profile", None)):
                        if isinstance(p, dict):
                            p["speech_verbosity"] = v
                    if callable(save_config):
                        save_config(app.cfg)
                    result["value"] = chosen
                elif action == "scenario":
                    import scenarios as _sc
                    pack = _sc.resolve_scenario(value)
                    _sc.apply_scenario_to_core(core or app, pack, save_config)
                    if isinstance(getattr(app, "cfg", None), dict):
                        app.cfg["director_scenario"] = pack.key if pack else _sc.NONE_KEY
                        if pack and pack.dual_voice_mode and str(app.cfg.get("dual_voice_mode") or "Off").lower() == "off":
                            app.cfg["dual_voice_mode"] = pack.dual_voice_mode
                    result["value"] = pack.key if pack else "none"
                elif action == "breeze_voice":
                    import pocket_voice_options as _pvo
                    bkey = str(value or "eleanor").strip().lower()
                    if bkey in _pvo.BREEZE_VOICES:
                        _pvo.remember_breeze_voice(bkey)
                        for c in (getattr(app, "cfg", None), getattr(core, "cfg", None)):
                            if isinstance(c, dict):
                                _pvo.apply_breeze_voice(c, bkey)
                                c["tts_backend"] = "breeze"
                        if callable(save_config):
                            save_config(app.cfg)
                        result["value"] = bkey
                else:
                    result["ok"] = False
                    result["error"] = f"Unknown action: {action}"
            except Exception as exc:
                result["ok"] = False
                result["error"] = str(exc)
            finally:
                done.set()

        try:
            app.root.after(0, _on_tk)
            done.wait(timeout=3.0)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return result

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, code: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/state":
                self._send(200, _snapshot())
            else:
                self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path != "/action":
                self._send(404, {"ok": False, "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            except Exception:
                self._send(400, {"ok": False, "error": "invalid json"})
                return
            self._send(200, _run_action(payload))

    try:
        server = ThreadingHTTPServer((BRIDGE_HOST, BRIDGE_PORT), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True, name="GwendolynVRHudBridge").start()
        app._vr_hud_bridge_server = server
        return server
    except OSError:
        return None
