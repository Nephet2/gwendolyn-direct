"""Veda-style Intent Concierge for Gwendolyn Studio.

Demonstrates typed-action intent-driven launching with explicit user consent:
  1. Takes a plain-English session request ("Eleanor + Vesper, slow burn, ReStim IMU
     Traffic-Light game, high density, launch phase 1").
  2. Plans a strictly-validated list of typed actions using:
       - Local llama-server (:8091) if already running, else
       - Local Ollama (:11434, preferring Gemma) if running, else
       - Built-in zero-VRAM deterministic parser (instant fallback).
  3. Presents a Veda-style Consent Card showing both plain-English actions and the
     exact typed JSON manifest before anything is applied or launched.
"""
from __future__ import annotations

import json
import re
import tkinter as tk
from tkinter import ttk
import urllib.request
from typing import Any, Callable


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: float = 2.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    s = str(text or "").strip()
    if not s:
        return None
    # Strip markdown fences if present
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    start = s.find("{")
    end = s.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        obj = json.loads(s[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _probe_vector_hardware(vector_base: str) -> dict[str, Any]:
    try:
        st = _http_json(f"{vector_base.rstrip('/')}/v1/state", timeout=0.45)
        rs = st.get("restim_sensors") or {}
        return {
            "vector_online": True,
            "civet_fresh": bool((st.get("civet") or {}).get("fresh")),
            "pawprints_fresh": bool((st.get("pawprints") or {}).get("fresh")),
            "restim_imu_fresh": bool((rs.get("imu") or {}).get("fresh")),
            "restim_as5311_fresh": bool((rs.get("as5311") or {}).get("fresh")),
        }
    except Exception:
        return {"vector_online": False}


def _build_system_prompt(catalog: dict[str, Any], hw: dict[str, Any]) -> str:
    compact_cat = {
        "personas": [{"key": k, "label": lbl} for k, lbl in catalog.get("cast_choices", [])[:24]],
        "voices": [{"key": k, "label": lbl} for k, lbl in catalog.get("voice_choices", [])[:16]],
        "scenarios": [{"key": k, "label": lbl} for k, lbl in catalog.get("scenario_choices", [])[:24]],
        "dual_modes": list(catalog.get("dual_modes", [])),
        "density_levels": list(catalog.get("density_levels", [])),
        "pov_modes": list(catalog.get("pov_modes", [])),
        "twist_levels": list(catalog.get("twist_levels", [])),
        "movement_games": list(catalog.get("movement_games", [])),
        "omni_models": [{"key": k, "label": lbl} for k, lbl in catalog.get("omni_models", [])],
        "civet_modes": [{"key": k, "label": lbl} for k, lbl in catalog.get("civet_modes", [])],
        "toggles": list(catalog.get("toggle_keys", [])),
    }
    return (
        "You are the Intent Concierge for Gwendolyn Studio (a local AI voice Director + Vector 1A controller).\n"
        "Convert the user's plain-English request into a STRICT JSON object of typed actions.\n"
        "Only include fields the user asked to change or clearly implied. NEVER invent keys not in the catalog.\n\n"
        f"LIVE HARDWARE: {json.dumps(hw)}\n"
        f"CATALOG: {json.dumps(compact_cat, ensure_ascii=False)}\n\n"
        "Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "summary": "1 concise sentence summarizing the plan",\n'
        '  "actions": [\n'
        '    {"type": "set_cast", "dual_voice_mode": "...", "slot1": "persona_key", "voice1": "voice_key", "slot2": "persona_key", "voice2": "voice_key"},\n'
        '    {"type": "set_scenario", "scenario_key": "scenario_key"},\n'
        '    {"type": "set_features", "narration_density": "...", "narrative_pov": "...", "twist_intensity": "...", "movement_game_mode": "...", "omni_model": "styletune|dommymommy", "civet_sensor_mode": "clench|swell", "toggles": {"use_civet_sensor": true, "use_restim_imu": true, "use_pawprints_sensor": false}},\n'
        '    {"type": "launch", "phase": "phase1|phase2|none"}\n'
        "  ],\n"
        '  "notes": "optional short tip or empty string"\n'
        "}\n"
        "Omit any action object or key that is not needed. Only include a launch action if the user explicitly asks to launch or start."
    )


def _try_llm_plan(prompt: str, catalog: dict[str, Any], hw: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    sys_msg = _build_system_prompt(catalog, hw)

    # 1. Try already-running llama-server (:8091)
    try:
        resp = _http_json(
            "http://127.0.0.1:8091/v1/chat/completions",
            {
                "model": "gemma",
                "temperature": 0.15,
                "max_tokens": 600,
                "messages": [
                    {"role": "system", "content": sys_msg},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=18.0,
        )
        content = (((resp.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        parsed = _extract_json_obj(content)
        if parsed and isinstance(parsed.get("actions"), list):
            return parsed, "Gemma (live llama-server :8091)"
    except Exception:
        pass

    # 2. Try local Ollama (:11434), preferring Gemma models
    try:
        tags = _http_json("http://127.0.0.1:11434/api/tags", timeout=1.2)
        models = [str(m.get("name") or "") for m in (tags.get("models") or []) if m.get("name")]
        if models:
            chosen = next((m for m in models if "gemma" in m.lower()), models[0])
            resp = _http_json(
                "http://127.0.0.1:11434/api/chat",
                {
                    "model": chosen,
                    "stream": False,
                    "format": "json",
                    "keep_alive": "30s",
                    "options": {"temperature": 0.15, "num_ctx": 8192},
                    "messages": [
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=60.0,
            )
            content = (resp.get("message") or {}).get("content") or ""
            parsed = _extract_json_obj(content)
            if parsed and isinstance(parsed.get("actions"), list):
                return parsed, f"{chosen} (Ollama :11434)"
    except Exception:
        pass

    return None, ""


def _fallback_parse(prompt: str, catalog: dict[str, Any]) -> dict[str, Any]:
    """Zero-VRAM deterministic fallback parser so Intent Concierge works even before any LLM starts."""
    low = prompt.lower()
    actions: list[dict[str, Any]] = []

    # --- Cast & Voices ---
    cast_act: dict[str, Any] = {"type": "set_cast"}
    matched_voices: list[str] = []
    for vkey, vlbl in catalog.get("voice_choices", []):
        token = vkey.replace("_", " ").lower()
        if re.search(rf"\b{re.escape(token)}\b", low):
            matched_voices.append(vkey)
    matched_personas: list[str] = []
    for pkey, plbl in catalog.get("cast_choices", []):
        name = plbl.split(" — ")[0].replace("[ST Card] ", "").replace(" [Custom]", "").strip().lower()
        if name and re.search(rf"\b{re.escape(name)}\b", low):
            matched_personas.append(pkey)

    if "solo" in low or "single voice" in low or "dual off" in low:
        cast_act["dual_voice_mode"] = "Off"
    elif "chime" in low:
        cast_act["dual_voice_mode"] = "Eleanor + Chime-in"
    elif "alternate only" in low:
        cast_act["dual_voice_mode"] = "Alternate Only"
    elif "bounce" in low or len(matched_voices) >= 2 or len(matched_personas) >= 2:
        cast_act["dual_voice_mode"] = "Alternate + Bounce"

    if len(matched_personas) >= 1:
        cast_act["slot1"] = matched_personas[0]
    if len(matched_personas) >= 2:
        cast_act["slot2"] = matched_personas[1]
    if len(matched_voices) >= 1:
        cast_act["voice1"] = matched_voices[0]
    if len(matched_voices) >= 2:
        cast_act["voice2"] = matched_voices[1]
    if len(cast_act) > 1:
        actions.append(cast_act)

    # --- Scenario ---
    for skey, slbl in catalog.get("scenario_choices", []):
        if slbl.lower() in low or skey.lower() in low:
            actions.append({"type": "set_scenario", "scenario_key": skey})
            break

    # --- Features & Sensors ---
    feat: dict[str, Any] = {"type": "set_features"}
    toggles: dict[str, bool] = {}

    for d in catalog.get("density_levels", []):
        if re.search(rf"\b{re.escape(d.lower())}\b", low):
            feat["narration_density"] = d
            break

    if "overheard" in low or "conspir" in low:
        feat["narrative_pov"] = "Overheard Conspiracy"
    elif "3rd person" in low or "third person" in low:
        feat["narrative_pov"] = "3rd Person (Narrator)"
    elif "playful mix" in low:
        feat["narrative_pov"] = "Playful Mix"
    elif "1st person" in low or "first person" in low:
        feat["narrative_pov"] = "1st Person (Direct)"

    if "wild" in low:
        feat["twist_intensity"] = "Wild"
    elif "dynamic" in low or "twist" in low:
        feat["twist_intensity"] = "Dynamic"
    elif "subtle" in low:
        feat["twist_intensity"] = "Subtle"

    if "no movement game" in low or "game off" in low or "traffic light off" in low:
        feat["movement_game_mode"] = "Off (No Movement Game)"
    elif "hold still only" in low or "composure" in low:
        feat["movement_game_mode"] = "Hold Still Only (Composure Test)"
    elif "green light only" in low:
        feat["movement_game_mode"] = "Green Light Only (Thrust Sync)"
    elif "traffic" in low or "red light" in low or "green light" in low or "movement game" in low:
        feat["movement_game_mode"] = "Traffic-Light (Red / Amber / Green)"

    if "dommy" in low or "novelty" in low:
        feat["omni_model"] = "dommymommy"
    elif "styletune" in low:
        feat["omni_model"] = "styletune"

    if "swell" in low or "balloon" in low:
        feat["civet_sensor_mode"] = "swell"
    elif "clench" in low:
        feat["civet_sensor_mode"] = "clench"

    if "no civet" in low or "without civet" in low:
        toggles["use_civet_sensor"] = False
    elif "civet" in low:
        toggles["use_civet_sensor"] = True

    if "no pawprint" in low or "without pawprint" in low:
        toggles["use_pawprints_sensor"] = False
    elif "pawprint" in low:
        toggles["use_pawprints_sensor"] = True

    if "no imu" in low or "without imu" in low:
        toggles["use_restim_imu"] = False
    elif "imu" in low or "hip thrust" in low:
        toggles["use_restim_imu"] = True

    if "as5311" in low:
        toggles["use_restim_as5311"] = ("no as5311" not in low and "without as5311" not in low)

    if toggles:
        feat["toggles"] = toggles
    if len(feat) > 1:
        actions.append(feat)

    # --- Launch intent ---
    if "phase 2" in low or "phase2" in low:
        actions.append({"type": "launch", "phase": "phase2"})
    elif "phase 1" in low or "phase1" in low or "launch" in low or "start session" in low:
        actions.append({"type": "launch", "phase": "phase1"})

    summary = "Planned session updates from your request." if actions else "No matching Studio settings were detected in that prompt."
    return {"summary": summary, "actions": actions, "notes": "Fast local parser used (no LLM server running yet)."}


def _sanitize_plan(raw: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Validate every typed action against the real Studio catalog so nothing invalid can ever execute."""
    valid_personas = {k for k, _ in catalog.get("cast_choices", [])}
    valid_voices = {k for k, _ in catalog.get("voice_choices", [])}
    valid_scenarios = {k for k, _ in catalog.get("scenario_choices", [])}

    def _match_key(val: Any, choices: list[tuple[str, str]], valid_set: set[str]) -> str | None:
        s = str(val or "").strip()
        if not s:
            return None
        if s in valid_set:
            return s
        low = s.lower()
        for k, lbl in choices:
            if k.lower() == low or k.lower().startswith(low + "_") or lbl.lower().startswith(low):
                return k
        for k, lbl in choices:
            if low in k.lower() or low in lbl.lower():
                return k
        return None
    valid_dual = set(catalog.get("dual_modes", []))
    valid_density = set(catalog.get("density_levels", []))
    valid_pov = set(catalog.get("pov_modes", []))
    valid_twist = set(catalog.get("twist_levels", []))
    valid_games = set(catalog.get("movement_games", []))
    valid_models = {k for k, _ in catalog.get("omni_models", [])}
    valid_civet = {k for k, _ in catalog.get("civet_modes", [])}
    valid_toggles = set(catalog.get("toggle_keys", []))

    clean_actions: list[dict[str, Any]] = []
    for act in raw.get("actions") or []:
        if not isinstance(act, dict):
            continue
        atype = str(act.get("type") or "").strip().lower()
        if atype == "set_cast":
            out: dict[str, Any] = {"type": "set_cast"}
            if act.get("dual_voice_mode") in valid_dual:
                out["dual_voice_mode"] = act["dual_voice_mode"]
            s1 = _match_key(act.get("slot1"), catalog.get("cast_choices", []), valid_personas)
            if s1:
                out["slot1"] = s1
            s2 = _match_key(act.get("slot2"), catalog.get("cast_choices", []), valid_personas)
            if s2:
                out["slot2"] = s2
            v1 = _match_key(act.get("voice1"), catalog.get("voice_choices", []), valid_voices)
            if v1:
                out["voice1"] = v1
            v2 = _match_key(act.get("voice2"), catalog.get("voice_choices", []), valid_voices)
            if v2:
                out["voice2"] = v2
            if len(out) > 1:
                clean_actions.append(out)
        elif atype == "set_scenario":
            sk = _match_key(act.get("scenario_key"), catalog.get("scenario_choices", []), valid_scenarios)
            if sk:
                clean_actions.append({"type": "set_scenario", "scenario_key": sk})
        elif atype == "set_features":
            out = {"type": "set_features"}
            if act.get("narration_density") in valid_density:
                out["narration_density"] = act["narration_density"]
            if act.get("narrative_pov") in valid_pov:
                out["narrative_pov"] = act["narrative_pov"]
            if act.get("twist_intensity") in valid_twist:
                out["twist_intensity"] = act["twist_intensity"]
            if act.get("movement_game_mode") in valid_games:
                out["movement_game_mode"] = act["movement_game_mode"]
            if act.get("omni_model") in valid_models:
                out["omni_model"] = act["omni_model"]
            if act.get("civet_sensor_mode") in valid_civet:
                out["civet_sensor_mode"] = act["civet_sensor_mode"]
            togs = act.get("toggles")
            if isinstance(togs, dict):
                ct = {k: bool(v) for k, v in togs.items() if k in valid_toggles}
                if ct:
                    out["toggles"] = ct
            if len(out) > 1:
                clean_actions.append(out)
        elif atype == "launch":
            ph = str(act.get("phase") or "none").lower()
            if ph in ("phase1", "phase2"):
                clean_actions.append({"type": "launch", "phase": ph})

    return {
        "summary": str(raw.get("summary") or "Planned Studio actions"),
        "actions": clean_actions,
        "notes": str(raw.get("notes") or ""),
    }


def plan_intent(prompt: str, catalog: dict[str, Any], vector_base: str = "http://127.0.0.1:11436") -> dict[str, Any]:
    hw = _probe_vector_hardware(vector_base)
    raw, engine = _try_llm_plan(prompt, catalog, hw)
    if raw is None:
        raw = _fallback_parse(prompt, catalog)
        engine = "Fast Local Parser (0 VRAM — no LLM server running)"
    plan = _sanitize_plan(raw, catalog)
    plan["engine"] = engine
    plan["hardware"] = hw
    return plan


def describe_actions(plan: dict[str, Any], catalog: dict[str, Any]) -> list[str]:
    pmap = dict(catalog.get("cast_choices", []))
    vmap = dict(catalog.get("voice_choices", []))
    smap = dict(catalog.get("scenario_choices", []))
    lines: list[str] = []
    for act in plan.get("actions") or []:
        t = act.get("type")
        if t == "set_cast":
            parts = []
            if "dual_voice_mode" in act:
                parts.append(f"Mode = {act['dual_voice_mode']}")
            if "slot1" in act:
                parts.append(f"Protagonist 1 = {pmap.get(act['slot1'], act['slot1'])}")
            if "voice1" in act:
                parts.append(f"Voice 1 = {vmap.get(act['voice1'], act['voice1'])}")
            if "slot2" in act:
                parts.append(f"Protagonist 2 = {pmap.get(act['slot2'], act['slot2'])}")
            if "voice2" in act:
                parts.append(f"Voice 2 = {vmap.get(act['voice2'], act['voice2'])}")
            lines.append("🎭 Cast & Voices: " + " · ".join(parts))
        elif t == "set_scenario":
            sk = act["scenario_key"]
            lines.append(f"🎬 Scenario: {smap.get(sk, sk)}")
        elif t == "set_features":
            parts = []
            for k, lbl in (
                ("narration_density", "Density"),
                ("narrative_pov", "POV"),
                ("twist_intensity", "Twists"),
                ("movement_game_mode", "Movement Game"),
                ("omni_model", "Omni Model"),
                ("civet_sensor_mode", "Civet Mode"),
            ):
                if k in act:
                    parts.append(f"{lbl} = {act[k]}")
            for tk_key, tv in (act.get("toggles") or {}).items():
                parts.append(f"{tk_key} = {'ON' if tv else 'OFF'}")
            lines.append("⚙️ Session Features: " + " · ".join(parts))
        elif t == "launch":
            ph = "Phase 1 (Launch & Arrange)" if act.get("phase") == "phase1" else "Phase 2 (Calibrate & Launch Gwendolyn)"
            lines.append(f"🚀 Launch Action Requested: {ph}")
    return lines


def show_consent_dialog(
    parent: tk.Misc,
    prompt: str,
    plan: dict[str, Any],
    catalog: dict[str, Any],
    on_apply: Callable[[dict[str, Any], bool], None],
) -> None:
    """Display a Veda-style explicit consent dialog before executing any typed actions."""
    win = tk.Toplevel(parent)
    win.title("Intent Concierge — Review & Consent")
    win.geometry("760x540")
    win.configure(bg="#0f172a")
    win.transient(parent)
    win.grab_set()

    top = tk.Frame(win, bg="#0b1220", padx=14, pady=10)
    top.pack(fill="x")
    tk.Label(top, text="✨ Intent Concierge — Typed Action Plan", bg="#0b1220", fg="#38bdf8", font=("Segoe UI", 12, "bold")).pack(anchor="w")
    tk.Label(top, text=f"Planner: {plan.get('engine', 'Local')}   ·   Request: \"{prompt}\"", bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 9), wraplength=720, justify="left").pack(anchor="w", pady=(2, 0))

    body = tk.Frame(win, bg="#0f172a", padx=14, pady=10)
    body.pack(fill="both", expand=True)

    tk.Label(body, text=plan.get("summary") or "", bg="#0f172a", fg="#f1f5f9", font=("Segoe UI", 10, "bold"), wraplength=720, justify="left").pack(anchor="w", pady=(0, 8))

    bullets = describe_actions(plan, catalog)
    card = tk.Frame(body, bg="#1e293b", padx=12, pady=10)
    card.pack(fill="x", pady=(0, 10))
    if bullets:
        for b in bullets:
            tk.Label(card, text=b, bg="#1e293b", fg="#e2e8f0", font=("Segoe UI", 9), wraplength=700, justify="left", anchor="w").pack(fill="x", pady=2)
    else:
        tk.Label(card, text="No Studio changes matched your request. Try naming a persona, voice, scenario, sensor, or movement game.", bg="#1e293b", fg="#fbbf24", font=("Segoe UI", 9), wraplength=700, justify="left").pack(fill="x")

    if plan.get("notes"):
        tk.Label(body, text=f"Note: {plan['notes']}", bg="#0f172a", fg="#94a3b8", font=("Segoe UI", 8, "italic"), wraplength=720, justify="left").pack(anchor="w", pady=(0, 6))

    tk.Label(body, text="Typed Action Manifest (Veda-style JSON — validated against Studio catalog):", bg="#0f172a", fg="#64748b", font=("Segoe UI", 8, "bold")).pack(anchor="w")
    raw_box = tk.Text(body, height=11, bg="#0b1220", fg="#a5f3fc", font=("Consolas", 9), relief="flat", padx=8, pady=6)
    raw_box.pack(fill="both", expand=True, pady=(4, 10))
    raw_box.insert("1.0", json.dumps({"actions": plan.get("actions", []), "hardware": plan.get("hardware", {})}, indent=2))
    raw_box.configure(state="disabled")

    has_actions = bool(plan.get("actions"))
    launch_act = next((a for a in (plan.get("actions") or []) if a.get("type") == "launch"), None)
    launch_lbl = (
        "Confirm & Launch Phase 2"
        if (launch_act and launch_act.get("phase") == "phase2")
        else "Confirm & Launch Phase 1"
    )

    btns = tk.Frame(body, bg="#0f172a")
    btns.pack(fill="x")

    tk.Button(btns, text="Cancel", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=14, pady=7, cursor="hand2", command=win.destroy).pack(side="right")

    if has_actions:
        def _do_apply(and_launch: bool) -> None:
            win.destroy()
            on_apply(plan, and_launch)

        tk.Button(
            btns,
            text=launch_lbl,
            bg="#0d9488" if launch_act else "#0284c7",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
            command=lambda: _do_apply(True),
        ).pack(side="right", padx=(0, 8))

        tk.Button(
            btns,
            text="Apply Settings Only",
            bg="#4f46e5",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
            command=lambda: _do_apply(False),
        ).pack(side="right", padx=(0, 8))
