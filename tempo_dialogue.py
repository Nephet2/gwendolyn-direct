"""Grounded tempo offers; capability questions never execute controls."""
import re
import time


def tempo_question_scale(text):
    t=re.sub(r'[^a-z0-9.]+',' ',str(text).lower()).strip()
    if not re.match(r'^(?:please )?(?:are you able to|can you|could you|would you be able to)\b',t):return None
    if not re.search(r'\b(?:tempo|speed|pace)\b',t):return None
    if re.search(r'\b\d+(?:[.]\d+)?\s*(?:seconds?|secs?|minutes?|mins?)\b',t):return None
    if re.search(r"\b(?:not|don t|never|explain|describe|why|speech|voice|speaking|narration|video|playback|focus|intensity|volume|pulse|stroke|texture|variation)\b",t):return None
    if re.search(r'\b(?:increase|quicken|faster|double|twice|2x)\b',t):return 2.
    if re.search(r'\b(?:decrease|reduce|slower|slow|half|halve|0.5x)\b',t):return .5
    if re.search(r'\b(?:normal|authored|original|restore|1x)\b',t):return 1.
    return None


def tempo_only(text):
    t=str(text).lower()
    return bool(re.search(r'\b(?:tempo|speed|pace)\b',t) and not re.search(
        r'\b(?:speech|voice|speaking|narration|video|playback|focus|glans|shaft|root|prostate|bottom|top|intensity|volume|pulse|stroke|texture|variation|preset)\b',t))


def offer_tempo(core,text,gw):
    scale=tempo_question_scale(text)
    if scale is None or gw.SESSION_MODE!='vector':return False
    if (getattr(core,'session_finish_stage','') or getattr(core,'modulation_held',False)
            or getattr(core,'vector_autonomous_held',False)):return False
    core.pending_proposal_text='';core.pending_proposal_action=None;core.pending_proposal_at=0.
    action=None
    if not gw.capability_allowed(core.profile,'vector_tempo_window'):
        reply='Tempo control is unavailable in the selected control profile.'
    else:
        try:
            state=core._refresh_authoritative_state(timeout=1.2)
        except Exception:
            reply='I can adjust authored tempo, but I cannot reach Vector to check it right now.'
        else:
            modifier=((state.get('capabilities') or {}).get('commands') or {}).get('modifier') or {}
            scales=modifier.get('tempo_scales',[])
            timeline=state.get('timeline') or {}
            if scale not in scales:
                reply='This Vector version does not advertise that tempo option. Please use the updated Vector copy.'
            elif scale!=1. and not (timeline.get('loaded') and timeline.get('synced')):
                reply='I can change authored tempo once its funscript timeline is loaded and synchronized in Vector. I have not changed anything.'
            else:
                action=('vector_tempo_window',{'scale':scale,'duration_seconds':15})
                if scale==1.:
                    reply='I can restore the authored tempo without changing the other modifiers. Shall I make that tempo change?'
                else:
                    verb='double' if scale==2. else 'halve'
                    reply=f'I can {verb} the authored tempo for 15 seconds, then return to its original pace. Shall I make that tempo change?'
    if action:
        core.pending_proposal_text=reply
        core.pending_proposal_action=action
        core.pending_proposal_at=time.monotonic()
    core._emit_local_turn(text,reply,gw.Timings(),'TEMPO-OFFER')
    return True
