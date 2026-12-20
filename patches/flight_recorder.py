"""Zero-PII Flight Recorder & Invariant Auditor for Gwendolyn Direct.

Records strictly structural turn telemetry (never user prose, assistant replies,
media filenames, or private lexicon entries) to `run/flight_recorder.jsonl`,
checks cross-turn invariants to catch cascading micro-failures early, and
exports a sanitized JSON diagnostic digest safe to hand to a developer or a
frontier overseer model.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence

TAG = "PATCH flight_recorder"
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
LATIN_RE = re.compile(r"[A-Za-z]")


def detect_script(text: str) -> str:
    """Classify text script without storing any of its content."""
    s = str(text or "")
    has_cyr = bool(CYRILLIC_RE.search(s))
    has_lat = bool(LATIN_RE.search(s))
    if has_cyr and has_lat:
        return "mixed"
    if has_cyr:
        return "cyrillic"
    if has_lat:
        return "latin"
    return "other"


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = max(0, min(len(s) - 1, int(round((len(s) - 1) * pct))))
    return round(float(s[idx]), 1)


def _available_count(state: Dict[str, Any], key: str) -> Optional[int]:
    sem_caps = ((state.get("capabilities") or {}).get("commands") or {}).get("semantic") or {}
    entry = sem_caps.get(key)
    if isinstance(entry, dict) and isinstance(entry.get("available"), list):
        return len(entry["available"])
    return None


def build_turn_record(
    core: Any,
    gw: Any,
    text: str,
    *,
    turn_seq: int,
    started_monotonic: float,
    timings: Any = None,
    direct_action: Any = None,
    tools_offered: Sequence[str] = (),
    read_only: bool = False,
    control_intent_flag: bool = False,
    voice_game_active: Optional[str] = None,
    live_json_chars: int = 0,
    had_exception: bool = False,
) -> Dict[str, Any]:
    """Build a strictly zero-PII structural telemetry record for one turn."""
    cfg = getattr(core, "cfg", None) or {}
    profile = getattr(core, "profile", None) or {}
    state = getattr(core, "last_live_state", None) or {}
    ledger = getattr(core, "last_action_ledger", None) or {}
    restim = state.get("restim") or {}
    ms = state.get("motion_source") or state.get("generated_motion") or {}
    act_rules = state.get("activity_rules") or {}

    requested = [str(x.get("name") or x) if isinstance(x, dict) else str(x) for x in (ledger.get("requested") or [])]
    executed = [str(x.get("name") or x) if isinstance(x, dict) else str(x) for x in (ledger.get("executed") or [])]
    failed_raw = ledger.get("failed") or []
    failed = [str(x.get("name") or x) if isinstance(x, dict) else str(x) for x in failed_raw]
    blocked_ro = sum(1 for x in failed_raw if isinstance(x, dict) and (x.get("blocked_read_only") or "read_only" in str(x.get("reason", ""))))
    blocked_unavail = sum(1 for x in failed_raw if isinstance(x, dict) and (x.get("unavailable_profile") or "unavailable" in str(x.get("reason", ""))))

    total_ms = round((time.monotonic() - started_monotonic) * 1000.0, 1)
    llm_ms = 0.0
    tts_ms = 0.0
    if timings is not None:
        l_start = float(getattr(timings, "llm_start", 0.0) or 0.0)
        l_done = float(getattr(timings, "llm_done", 0.0) or 0.0)
        if l_done > l_start > 0.0:
            llm_ms = round((l_done - l_start) * 1000.0, 1)
        t_req = float(getattr(timings, "tts_request", 0.0) or 0.0)
        t_first = float(getattr(timings, "tts_first_audio", 0.0) or 0.0)
        if t_first > t_req > 0.0:
            tts_ms = round((t_first - t_req) * 1000.0, 1)

    words = [w for w in str(text or "").split() if w]
    return {
        "schema": "gwendolyn.flight_record.v1",
        "ts_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "turn_seq": int(turn_seq),
        "app_version": str(getattr(gw, "APP_VERSION", "unknown")),
        "session_mode": str(getattr(gw, "SESSION_MODE", "vector")),
        "autonomy": str(profile.get("autonomy") or "unknown"),
        "compact_prompt_mode": bool(cfg.get("compact_prompt_mode", False)),
        "input_meta": {
            "char_len": len(str(text or "")),
            "word_count": len(words),
            "script": detect_script(text),
        },
        "routing": {
            "read_only": bool(read_only),
            "control_intent": bool(control_intent_flag),
            "voice_game_active": voice_game_active,
            "direct_action_tool": direct_action[0] if isinstance(direct_action, tuple) and direct_action else None,
        },
        "prompt_metrics": {
            "live_json_chars": int(live_json_chars),
            "history_len": len(getattr(core, "history", None) or []),
            "tools_offered_count": len(tools_offered),
            "tools_offered_names": list(tools_offered)[:8],
        },
        "latency_ms": {
            "total_turn_ms": total_ms,
            "llm_ms": llm_ms,
            "tts_first_audio_ms": tts_ms,
        },
        "execution": {
            "requested_tools": requested,
            "executed_tools": executed,
            "failed_tools": failed,
            "blocked_read_only": int(blocked_ro),
            "blocked_unavailable_profile": int(blocked_unavail),
            "proposal_captured": bool(getattr(core, "pending_proposal_action", None)),
            "had_exception": bool(had_exception),
        },
        "state_snapshot": {
            "engine_state": str(state.get("engine_state") or "unknown"),
            "running": state.get("running"),
            "output_enabled": state.get("output_enabled"),
            "primary_connected": restim.get("primary_connected"),
            "prostate_connected": restim.get("prostate_connected"),
            "available_texture_count": _available_count(state, "texture"),
            "available_variation_count": _available_count(state, "variation"),
            "available_symphony_count": _available_count(state, "symphony_mix"),
            "intervention_count": int(getattr(core, "intervention_count", 0) or 0),
            "intervention_target": int(getattr(core, "intervention_target", 0) or 0),
            "review_due": bool(ms.get("review_due", False)) if isinstance(ms, dict) else False,
            "activity_rules_enabled": bool(act_rules.get("enabled", False)) if isinstance(act_rules, dict) else False,
        },
    }


def audit_records(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run deterministic invariant checks over structural flight records."""
    findings: List[Dict[str, Any]] = []

    def add(severity: str, code: str, message: str, turns: Sequence[int]) -> None:
        findings.append({
            "severity": severity,
            "code": code,
            "message": message,
            "count": len(turns),
            "sample_turns": list(turns[:10]),
        })

    ro_tools_turns: List[int] = []
    ro_exec_turns: List[int] = []
    ro_prop_turns: List[int] = []
    unavail_turns: List[int] = []
    failed_turns: List[int] = []
    bloat_turns: List[int] = []
    slow_turns: List[int] = []
    non_latin_zero_tools: List[int] = []
    exc_turns: List[int] = []

    stuck_recovery_streak = 0
    stuck_recovery_turns: List[int] = []
    review_due_streak = 0
    review_due_turns: List[int] = []

    for rec in records:
        seq = int(rec.get("turn_seq", 0))
        routing = rec.get("routing") or {}
        pm = rec.get("prompt_metrics") or {}
        lat = rec.get("latency_ms") or {}
        ex = rec.get("execution") or {}
        st = rec.get("state_snapshot") or {}
        inp = rec.get("input_meta") or {}

        read_only = bool(routing.get("read_only"))
        if read_only:
            if int(pm.get("tools_offered_count", 0)) > 0:
                ro_tools_turns.append(seq)
            if ex.get("executed_tools"):
                ro_exec_turns.append(seq)
            if ex.get("proposal_captured"):
                ro_prop_turns.append(seq)

        if int(ex.get("blocked_unavailable_profile", 0)) > 0:
            unavail_turns.append(seq)
        if ex.get("failed_tools"):
            failed_turns.append(seq)
        if ex.get("had_exception"):
            exc_turns.append(seq)

        live_chars = int(pm.get("live_json_chars", 0))
        cap = 2600 if rec.get("compact_prompt_mode") else 8500
        if live_chars > cap:
            bloat_turns.append(seq)

        if float(lat.get("llm_ms", 0.0)) > 10000.0 or float(lat.get("total_turn_ms", 0.0)) > 15000.0:
            slow_turns.append(seq)

        if (
            inp.get("script") in ("cyrillic", "mixed")
            and routing.get("control_intent")
            and not routing.get("direct_action_tool")
            and int(pm.get("tools_offered_count", 0)) == 0
        ):
            non_latin_zero_tools.append(seq)

        ic = int(st.get("intervention_count", 0))
        it = int(st.get("intervention_target", 0))
        if it > 0 and ic >= it:
            stuck_recovery_streak += 1
            if stuck_recovery_streak >= 3:
                stuck_recovery_turns.append(seq)
        else:
            stuck_recovery_streak = 0

        if st.get("review_due"):
            review_due_streak += 1
            if review_due_streak >= 4:
                review_due_turns.append(seq)
        else:
            review_due_streak = 0

    if ro_exec_turns:
        add("CRITICAL", "READ_ONLY_MUTATION_EXECUTED", "A mutating tool executed on a read-only/prohibited turn.", ro_exec_turns)
    if ro_tools_turns:
        add("HIGH", "READ_ONLY_TOOLS_OFFERED", "Mutating tools were offered to the LLM on a read-only turn.", ro_tools_turns)
    if ro_prop_turns:
        add("HIGH", "READ_ONLY_PROPOSAL_CAPTURED", "A conversational proposal was captured on a read-only turn.", ro_prop_turns)
    if exc_turns:
        add("HIGH", "TURN_EXCEPTION", "An unhandled exception occurred during turn processing.", exc_turns)
    if stuck_recovery_turns:
        add("HIGH", "STUCK_RECOVERY_LOOP", "intervention_count stayed >= intervention_target for 3+ consecutive turns.", stuck_recovery_turns)
    if len(failed_turns) >= 2:
        add("HIGH", "REPEATED_TOOL_FAILURES", "Multiple turns recorded failed tool executions.", failed_turns)
    if len(unavail_turns) >= 2:
        add("MEDIUM", "REPEATED_UNAVAILABLE_PROFILE", "LLM repeatedly attempted unavailable Texture/Variation profiles.", unavail_turns)
    if bloat_turns:
        add("MEDIUM", "PROMPT_BLOAT_RISK", "Live JSON size approached or exceeded the prompt budget ceiling.", bloat_turns)
    if slow_turns:
        add("MEDIUM", "LATENCY_SPIKE", "LLM or total turn latency exceeded threshold (>10s LLM / >15s total).", slow_turns)
    if non_latin_zero_tools:
        add("MEDIUM", "NON_LATIN_ZERO_TOOLS_ON_CONTROL", "Non-Latin control turn had no fast-path action and 0 tools offered.", non_latin_zero_tools)
    if review_due_turns:
        add("LOW", "REVIEW_DUE_UNHANDLED", "motion_source.review_due remained True for 4+ consecutive turns.", review_due_turns)

    return findings


def build_diagnostic_digest(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Produce a sanitized, zero-PII diagnostic digest for overseer review."""
    findings = audit_records(records)
    llm_lat = [float((r.get("latency_ms") or {}).get("llm_ms", 0.0)) for r in records if float((r.get("latency_ms") or {}).get("llm_ms", 0.0)) > 0.0]
    tot_lat = [float((r.get("latency_ms") or {}).get("total_turn_ms", 0.0)) for r in records]
    live_sizes = [int((r.get("prompt_metrics") or {}).get("live_json_chars", 0)) for r in records if int((r.get("prompt_metrics") or {}).get("live_json_chars", 0)) > 0]
    scripts = Counter(str((r.get("input_meta") or {}).get("script", "other")) for r in records)
    versions = sorted({str(r.get("app_version") or "unknown") for r in records})

    total_exec = sum(len((r.get("execution") or {}).get("executed_tools") or []) for r in records)
    total_fail = sum(len((r.get("execution") or {}).get("failed_tools") or []) for r in records)
    total_ro_blk = sum(int((r.get("execution") or {}).get("blocked_read_only", 0)) for r in records)
    total_unavail_blk = sum(int((r.get("execution") or {}).get("blocked_unavailable_profile", 0)) for r in records)

    return {
        "schema": "gwendolyn.overseer_digest.v1",
        "privacy_guarantee": "Zero user prose, zero assistant prose, zero media filenames, zero PII.",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_versions": versions,
        "turns_recorded": len(records),
        "compact_prompt_turns": sum(1 for r in records if r.get("compact_prompt_mode")),
        "script_breakdown": dict(scripts),
        "latency_ms": {
            "llm_p50": _percentile(llm_lat, 0.50),
            "llm_p95": _percentile(llm_lat, 0.95),
            "llm_max": round(max(llm_lat), 1) if llm_lat else 0.0,
            "total_p50": _percentile(tot_lat, 0.50),
            "total_p95": _percentile(tot_lat, 0.95),
        },
        "live_json_chars": {
            "avg": round(sum(live_sizes) / len(live_sizes), 1) if live_sizes else 0.0,
            "max": max(live_sizes) if live_sizes else 0,
        },
        "execution_totals": {
            "executed_tools": total_exec,
            "failed_tools": total_fail,
            "blocked_read_only": total_ro_blk,
            "blocked_unavailable_profile": total_unavail_blk,
        },
        "invariant_status": "CLEAN" if not findings else "FINDINGS_DETECTED",
        "findings": findings,
    }


def load_flight_log(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def append_flight_record(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def install(gw: Any, run_dir: Path, log: Any = print) -> bool:
    """Install the zero-PII Flight Recorder onto GwendolynCore."""
    cls = gw.GwendolynCore
    if getattr(cls, "_flight_recorder_installed", False):
        return True
    cls._flight_recorder_installed = True

    log_path = Path(run_dir) / "flight_recorder.jsonl"
    gw._flight_recorder_path = log_path

    orig_live_context = cls.live_context

    def live_context(self: Any) -> str:
        res = orig_live_context(self)
        try:
            self._fr_last_live_chars = len(res) if isinstance(res, str) else 0
        except Exception:
            pass
        return res

    cls.live_context = live_context

    orig_handle = cls.handle_text

    def handle_text(self: Any, text: str, timings: Any = None) -> None:
        started = time.monotonic()
        seq = int(getattr(self, "_fr_turn_seq", 0)) + 1
        self._fr_turn_seq = seq
        self._fr_last_live_chars = 0
        # Snapshot ledger lengths before the turn so fast local turns never echo stale background conductor tools.
        _pre_ledger = getattr(self, "last_action_ledger", None)
        _pre_req = len(_pre_ledger.get("requested") or []) if isinstance(_pre_ledger, dict) else 0
        _pre_exec = len(_pre_ledger.get("executed") or []) if isinstance(_pre_ledger, dict) else 0
        _pre_fail = len(_pre_ledger.get("failed") or []) if isinstance(_pre_ledger, dict) else 0
        _pre_ref = _pre_ledger

        read_only = False
        ctrl_flag = False
        direct_act = None
        offered_names: List[str] = []
        vg_active: Optional[str] = None
        had_exc = False

        try:
            read_only = bool(gw.is_read_only_or_prohibited_request(text))
        except Exception:
            pass
        try:
            import dialogue_policy as _dp
            ctrl_flag = bool(_dp.control_intent(text))
        except Exception:
            pass
        try:
            if not read_only:
                vec_stopped = str((getattr(self, "last_live_state", None) or {}).get("engine_state", "")).lower() == "stopped"
                direct_act = gw.direct_vector_action(text, vector_stopped=vec_stopped)
                tools = gw.select_tools_for_turn(text, getattr(self, "pending_proposal_text", "") or "")
                offered_names = [str((t.get("function") or {}).get("name") or "") for t in (tools or []) if isinstance(t, dict)]
        except Exception:
            pass
        try:
            import voice_games as _vg
            vg_active = _vg.active_game(self)
        except Exception:
            pass

        try:
            return orig_handle(self, text, timings)
        except Exception:
            had_exc = True
            raise
        finally:
            try:
                _post_ledger = getattr(self, "last_action_ledger", None)
                if (
                    _post_ledger is _pre_ref
                    and isinstance(_post_ledger, dict)
                    and len(_post_ledger.get("requested") or []) == _pre_req
                    and len(_post_ledger.get("executed") or []) == _pre_exec
                    and len(_post_ledger.get("failed") or []) == _pre_fail
                    and _pre_req > 0
                ):
                    # Ledger was untouched during this turn (stale background conductor actions) — record empty for this turn.
                    _saved_ledger = self.last_action_ledger
                    self.last_action_ledger = {"requested": [], "executed": [], "failed": []}
                else:
                    _saved_ledger = None
                rec = build_turn_record(
                    self,
                    gw,
                    text,
                    turn_seq=seq,
                    started_monotonic=started,
                    timings=timings,
                    direct_action=direct_act,
                    tools_offered=offered_names,
                    read_only=read_only,
                    control_intent_flag=ctrl_flag,
                    voice_game_active=vg_active,
                    live_json_chars=int(getattr(self, "_fr_last_live_chars", 0) or 0),
                    had_exception=had_exc,
                )
                if _saved_ledger is not None:
                    self.last_action_ledger = _saved_ledger
                append_flight_record(log_path, rec)
            except Exception:
                pass

    cls.handle_text = handle_text
    log(f"{TAG} installed: writing zero-PII structural telemetry to {log_path}")
    return True


def attach(app: Any, save_config: Any, run_dir: Path, parent: Any = None) -> None:
    """Attach the Flight Recorder & Overseer Audit card to Session Features."""
    from tkinter import filedialog, messagebox, ttk

    log_path = Path(run_dir) / "flight_recorder.jsonl"
    container = parent or app.root
    box = ttk.LabelFrame(container, text="Flight Recorder & Overseer Audit (Zero-PII)", padding=6)
    box.pack(fill="x", pady=(0, 6))

    status_var = app.tk.StringVar(value="Recording structural telemetry locally (zero transcripts or PII).")

    def _refresh() -> Dict[str, Any]:
        recs = load_flight_log(log_path)
        digest = build_diagnostic_digest(recs)
        n_find = len(digest["findings"])
        status_var.set(
            f"Recorded turns: {digest['turns_recorded']} · Invariants: {digest['invariant_status']} ({n_find} finding(s)) · "
            f"LLM p50: {digest['latency_ms']['llm_p50']} ms · Max live JSON: {digest['live_json_chars']['max']} chars"
        )
        return digest

    def _run_audit() -> None:
        digest = _refresh()
        if not digest["findings"]:
            messagebox.showinfo(
                "Flight Recorder Audit",
                f"All invariants CLEAN across {digest['turns_recorded']} recorded turn(s).\n\n"
                f"LLM p50/p95: {digest['latency_ms']['llm_p50']} / {digest['latency_ms']['llm_p95']} ms\n"
                f"Max live JSON: {digest['live_json_chars']['max']} chars",
            )
            return
        lines = [f"[{f['severity']}] {f['code']} (x{f['count']}): {f['message']}" for f in digest["findings"]]
        messagebox.showwarning(
            "Flight Recorder Audit — Findings Detected",
            "\n".join(lines),
        )

    def _export() -> None:
        digest = _refresh()
        path = filedialog.asksaveasfilename(
            title="Export Sanitized Overseer Digest (.json)",
            initialfile="gwendolyn_diagnostic_digest.json",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        Path(path).write_text(json.dumps(digest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        messagebox.showinfo("Flight Recorder", f"Exported zero-PII diagnostic digest to:\n{path}")

    def _clear() -> None:
        if log_path.exists():
            log_path.unlink()
        _refresh()

    row = ttk.Frame(box)
    row.pack(fill="x", pady=(0, 4))
    ttk.Button(row, text="Run Audit", command=_run_audit).pack(side="left", padx=(0, 6))
    ttk.Button(row, text="Export Sanitized Digest…", command=_export).pack(side="left", padx=(0, 6))
    ttk.Button(row, text="Clear Log", command=_clear).pack(side="right")
    ttk.Label(box, textvariable=status_var, foreground="#475569", wraplength=850).pack(anchor="w")
    _refresh()


def main(argv: Optional[Sequence[str]] = None) -> int:
    import sys

    args = list(argv if argv is not None else sys.argv[1:])
    path = Path(args[0]) if args else Path("run/flight_recorder.jsonl")
    recs = load_flight_log(path)
    digest = build_diagnostic_digest(recs)
    print(json.dumps(digest, indent=2, ensure_ascii=False))
    return 0 if not digest["findings"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
