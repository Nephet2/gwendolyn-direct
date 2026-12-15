"""Execute a single delegated proposal through existing validated Vector tools."""
import re
import time

# Never arm/resume output, generate motion, trigger events or load whole presets here.
BOUNDED={'vector_secondary_pulse','vector_set_texture','vector_set_variation','vector_set_symphony_mix',
         'vector_top_spatial_gain','vector_bottom_spatial_gain','vector_set_top_focus','vector_set_bottom_focus',
         'vector_set_primary_spatial','vector_set_secondary_spatial',
         'vector_adjust_stroke_range','vector_set_targeting','vector_tempo_window',
         'vector_restore_modifiers','vector_cancel_events'}

def apply_proposal(core,text,parse,allowed,has_cue):
    if getattr(getattr(core,'dialogue_thread',None),'conversation_only',False):return text
    if core.profile.get('autonomy')!='Delegated' or not has_cue(text):return text
    if core._autonomous_interrupted() or getattr(core,'recording',False):return text
    if any(getattr(core,k,False) for k in ('vector_autonomous_held','modulation_held','session_finish_active')):return text
    if getattr(core,'session_finish_stage',''):return text
    if core._proposal_mentions_multiple_actions(text):return text
    if (getattr(core,'last_action_ledger',{}) or {}).get('executed'):return text
    # A vibration metaphor is not an independent ReStim control. Never reinterpret it.
    candidate=parse(text,vector_stopped=False)
    if re.search(r'\b(?:vibration|vibrator|buzz)\w*\b',text,re.I) and not (candidate and candidate[0]=='vector_secondary_pulse'):
        return 'Vector can change pulse and texture settings, but I cannot independently add vibration to a ReStim channel with the available controls. I have left the settings unchanged.'
    action=parse(text,vector_stopped=False)
    if not action or action[0] not in BOUNDED or not allowed(core.profile,action[0]):return text
    try:state=core._refresh_authoritative_state(timeout=1.2)
    except Exception:return 'I could not check Vector, so I have left the settings unchanged.'
    if str(state.get('engine_state','')).lower()!='running' or not state.get('output_enabled',False):return text
    if core._autonomous_interrupted() or getattr(core,'recording',False):return text
    if core._action_is_noop(*action):return 'That setting is already in place, so I am holding it steady.'
    core.reset_action_ledger()
    try:result=core.execute_tool(*action)
    except Exception:return 'I could not complete that Vector change. I have not confirmed a new setting.'
    core.pending_proposal_text='';core.pending_proposal_action=None;core.pending_proposal_at=0.0
    if not core._verified_control(action[0],action[1],result):
        return 'I could not verify that Vector change, so I will not describe it as applied.'
    core.last_proactive_proposal_at=time.monotonic()
    core._journal_event('delegated_vector_change',{'action':{'name':action[0],'args':action[1]},'reason':text,'verified':True})
    receipt=core._grounded_confirmation()
    reason=re.search(r'\bbecause\s+(.+?)(?:[.!?]|$)',text,re.I)
    why=(' I chose that because '+reason.group(1).strip()+'.') if reason else ' I chose that to introduce a measured contrast while keeping the current session moving.'
    return receipt+why
