"""Dialogue routing, conversational continuity and secondary pulse capability hooks."""
import json,re,threading,time
from tempo_dialogue import offer_tempo, tempo_only

PULSE_TOOL='vector_secondary_pulse'

def control_intent(text):
    try:
        import multilingual_routing as _ml
        ml_res=_ml.control_intent(text)
        if ml_res is not None:return ml_res
    except Exception:
        pass
    t=re.sub(r'[^a-z0-9+%.\-]+',' ',str(text).lower()).strip()
    # Discussion, reported sensation and requests for narration are not controls.
    if re.search(r'\b(?:tell|describe|narrate|story|talk|conversation|topic|explain|imagine|remember|why|what would|what can|report|read[\s\-]+only|no changes?|check if|check whether|verify if|verify whether)\b',t):return False
    if re.match(r'^(?:is|are|was|were|what|which)\b',t):return False
    if re.search(r'\bis (?:the )?(?:vector|engine|output|rolling variety|depth spread|moving focus|primary restim|prostate restim|secondary restim|prostate|primary|secondary) (?:on|off|enabled|disabled|running|stopped|active|paused|connected|disconnected|in neutral)\b',t):return False
    if re.match(r'^(?:yes|no|i feel|i felt|it feels|that feels|i like|i love|i prefer|i think|i was|i am|i m)\b',t) and not re.search(r'\b(?:please (?:set|change|raise|lower)|yes (?:please )?(?:do it|go ahead)|set (?:the )?(?:pulse|texture|volume))\b',t):return False
    if re.fullmatch(r'(?:please )?(?:stop|hold|pause|resume|neutral)(?: (?:vector|output|everything|now|immediately|please)){0,3}',t):return True
    if re.search(r'\b(?:don t|do not|never|avoid|without (?:making|executing|applying|proposing|changing|modifying)|not a (?:control )?(?:request|command)|leave|keep.*(?:unchanged|as is|alone|the same))\b',t):return False
    verb=re.search(r'\b(?:set|change|adjust|switch|increase|decrease|raise|lower|reduce|restore|reset|apply|enable|disable|turn|make|use|start|stop|hold|resume|narrow|widen|double|halve)\b',t)
    dimension=re.search(r'\b(?:vector|pulse|width|rate|rise|texture|smooth\w*|rough\w*|stronger|weaker|variation|volume|intensity|focus|tempo|stroke|modulation|signal|lane|carrier|secondary|primary|prostate|bottom|top)\b',t)
    if verb and dimension:return True
    return bool(re.fullmatch(r'(?:a little |slightly |much )?(?:softer|gentler|stronger|weaker|faster|slower)(?: please)?',t))

def pending_approval(core,text):
    t=str(text).strip().lower().rstrip('.!')
    if t in ('can you do that?','could you do that?'):t=t[:-1]
    bg_approved=False
    try:
        import multilingual_routing as _ml
        bg_approved=_ml.is_approval(text)
    except Exception:
        bg_approved=False
    if not bg_approved and not re.fullmatch(r'(?:yes|yes please|please do|yes do it|yes please do|do it|go ahead|please proceed|proceed|can you do that|could you do that)',t):return False
    proposal=getattr(core,'pending_proposal_text','')
    if not proposal or not getattr(core,'pending_proposal_action',None):return False
    if time.monotonic()-getattr(core,'pending_proposal_at',0)>90:return False
    history=getattr(core,'history',[])
    if not history or history[-1].get('role')!='assistant' or history[-1].get('content')!=proposal:return False
    # A yes to a story question must never become approval of an embedded proposal.
    return proposal.count('?')==1 and bool(re.search(r'(?:shall i (?:do|apply|make)|would you like me to (?:do|apply|make)|shall we (?:do|apply))[^?]*\?\s*$',proposal,re.I))

def pulse_action(text):
    if not control_intent(text) or not re.search(r'\b(?:secondary|second|bottom|prostate)\b',text,re.I) or not re.search(r'\bpulse\b',text,re.I):return None
    if re.search(r'\b(?:restore|reset|follow vector unchanged)\b',text,re.I):return PULSE_TOOL,{'mode':'Follow Vector'}
    fields={'width':'width_adjust','rate':'rate_adjust','frequency':'rate_adjust','rise':'rise_adjust'}
    for word,key in fields.items():
        if not re.search(r'\b'+word+r'\b',text,re.I):continue
        number=re.search(r'([+\-]?\d+(?:\.\d+)?)\s*(?:%|percent)',text,re.I)
        if number and re.search(r'\b(?:set|adjust)\b.*\bto\b',text,re.I):
            value=float(number.group(1))
            if re.search(r'\b(?:down|decrease|reduce|lower|less)\b',text,re.I):value=-abs(value)
            return PULSE_TOOL,{'mode':'Follow Vector + adjustment',key:value}
    return None

def capability_note(core,gw):
    state=getattr(core,'last_live_state',{}) or {}
    commands=(state.get('capabilities') or {}).get('commands') or {}
    semantic=commands.get('semantic') or {}
    actual={k:v.get('available',[]) for k,v in semantic.items() if isinstance(v,dict) and 'available' in v}
    pulse=commands.get('secondary_pulse') or {}
    names=[n for n in gw.TOOLS_BY_NAME if n.startswith('vector_') and gw.capability_allowed(core.profile,n)]
    if not pulse.get('enabled') and PULSE_TOOL in names:names.remove(PULSE_TOOL)
    return ('LIVE CONTROL CATALOGUE (capability, not authority): '+json.dumps({'tools':names,'captured_choices':actual,'secondary_pulse':pulse,'authored_tempo':commands.get('modifier',{})})+
        '\nUse only currently available captured choices. Secondary pulse means secondary ReStim only, relative follow adjustments -30 to +30 percent, or restoring Follow Vector. Offsets are absolute settings; for a relative increase, calculate the new offset from current live settings. Independent steady/cycle modes remain manual. Never substitute primary controls or volume. No device acknowledgement means no success claim. A descriptive conversation or sensor reading never authorizes a tool.')

def install(gw):
    cls=gw.GwendolynCore
    schema={'type':'function','function':{'name':PULSE_TOOL,'description':'Adjust only secondary ReStim relative pulse rate/width/rise within -30 to +30 percent, or restore Follow Vector. Requires live advertised support and running connected secondary output. Preserve omitted fields.','parameters':{'type':'object','properties':{'mode':{'type':'string','enum':['Follow Vector','Follow Vector + adjustment']},**{k:{'type':'number','minimum':-30,'maximum':30} for k in ('rate_adjust','width_adjust','rise_adjust')}},'additionalProperties':False}}}
    gw.TOOLS.append(schema);gw.TOOLS_BY_NAME[PULSE_TOOL]=schema
    parse=gw.direct_vector_action
    gw.direct_vector_action=lambda text,vector_stopped=False: pulse_action(text) or parse(text,vector_stopped=vector_stopped)
    select=gw.select_tools_for_turn
    def select_tools(text,pending_proposal=''):
        combined=str(text)+' '+str(pending_proposal)
        if tempo_only(combined):return gw._tool_subset('vector_tempo_window')
        if control_intent(combined) and re.search(r'\b(?:secondary|second|bottom|prostate)\b',combined,re.I) and re.search(r'\bpulse\b',combined,re.I):return [schema]
        return select(text,pending_proposal)
    gw.select_tools_for_turn=select_tools
    original_handle=cls.handle_text
    def handle(self,text,*a,**kw):
        if offer_tempo(self,text,gw):return
        if not hasattr(self,'dialogue_thread'):self.dialogue_thread=threading.local()
        ctx=self.dialogue_thread
        approval=pending_approval(self,text) if gw.SESSION_MODE=='vector' else False
        ctx.conversation_only=gw.SESSION_MODE=='vector' and not control_intent(text) and not approval
        ctx.user_text=text
        ctx.approval=approval
        if re.search(r'\b(?:i have to go|i need to leave|goodbye|good night|stop narrat|pause narrat|be quiet)\b',text,re.I):
            self.narration_pause_until=time.monotonic()+86400
        elif re.search(r'\b(?:resume|start|continue) narration\b',text,re.I):self.narration_pause_until=0
        if ctx.conversation_only:
            self.pending_proposal_text='';self.pending_proposal_action=None;self.pending_proposal_at=0
            if not re.search(r'\b(?:back to|return to|continue|topic|narration)\b',text,re.I) and len(text.strip())>12:
                self.dialogue_topic=(getattr(self,'dialogue_topic',[])+[text[:500]])[-4:]
        try:return original_handle(self,text,*a,**kw)
        finally:ctx.conversation_only=False;ctx.user_text=''
    cls.handle_text=handle
    original_chat=cls.ollama_chat
    def chat(self,messages,tools=None,phase='turn'):
        ctx=getattr(self,'dialogue_thread',None)
        conversational=bool(ctx and getattr(ctx,'conversation_only',False))
        note=capability_note(self,gw)+'\nCURRENT CONVERSATIONAL THREAD: '+json.dumps(getattr(self,'dialogue_topic',[]))
        analysis=((getattr(self,'last_live_state',{}) or {}).get('timeline') or {}).get('script_analysis') or {}
        if analysis.get('available'):
            note+='\nORIGINAL FUNSCRIPT PASSAGE CONTEXT: '+json.dumps(analysis)
            note+='\nUse this to pace narration while continuing the existing subject. It describes authored motion only: never infer video scenes, user feelings or actual electrical intensity. It grants no control authority. Current/next passages require position_valid; manual preview is not live player evidence. A paused player is paused, not approaching a transition in wall-clock time.'
        note+='\nContinue the established topic and answer the user before introducing a new question. A setting acknowledgement must not replace dialogue. Vary observations and sentence openings; avoid Done-style status reports. Respect stop, hold and departure immediately.'
        if tools:
            commands=((getattr(self,'last_live_state',{}) or {}).get('capabilities') or {}).get('commands') or {}
            semantic=commands.get('semantic') or {}
            filtered=[]
            for tool in tools:
                name=tool['function']['name']
                if not gw.capability_allowed(self.profile,name):continue
                if name==PULSE_TOOL and not commands.get('secondary_pulse',{}).get('enabled'):continue
                key={'vector_set_texture':'texture','vector_set_variation':'variation'}.get(name)
                if key and key in semantic and not semantic[key].get('available'):continue
                filtered.append(tool)
            tools=filtered or None
        if conversational:
            tools=None
            note+='\nTHIS IS DIALOGUE, NOT CONTROL. No settings changes, action proposals or approval requests. Interpret yes/no and sensation reports as answers to your conversational question. Continue its imagery, direction and subject.'
        messages=list(messages)+[{'role':'system','content':note}]
        return original_chat(self,messages,tools,phase=phase)
    cls.ollama_chat=chat
    execute=cls._execute_tool
    def action(self,name,args):
        ctx=getattr(self,'dialogue_thread',None)
        if ctx and getattr(ctx,'conversation_only',False) and name.startswith(('vector_','signal_lab_')) and name not in ('vector_get_state','signal_lab_get_state','vector_stop','vector_neutral','signal_lab_neutral'):
            return {'ok':False,'error':'Dialogue turn cannot change output'}
        if name!=PULSE_TOOL:return execute(self,name,args)
        if not gw.capability_allowed(self.profile,name):return {'ok':False,'error':'Secondary control unavailable in this profile'}
        if getattr(self,'modulation_held',False) or getattr(self,'vector_autonomous_held',False) or getattr(self,'session_finish_stage',''):
            return {'ok':False,'error':'Session is held or closing'}
        if not args or set(args)-{'mode','rate_adjust','width_adjust','rise_adjust'}:return {'ok':False,'error':'Invalid secondary pulse fields'}
        state=self._refresh_authoritative_state(timeout=1.2)
        if not ((state.get('capabilities') or {}).get('commands') or {}).get('secondary_pulse',{}).get('enabled'):
            return {'ok':False,'error':'Restart updated Vector to expose secondary pulse control'}
        self.last_action_ledger['requested'].append({'name':name,'args':dict(args)})
        try:
            accepted=self.vector_post('/v1/pulse/secondary',args)
            if not accepted.get('ok'):raise ValueError(accepted.get('error','Vector rejected pulse change'))
            state=self._refresh_authoritative_state(timeout=1.2)
            result={'ok':True,'accepted':accepted,'state':state}
            if not self._verified_control(name,args,result):raise ValueError('Secondary pulse readback did not match')
            self.last_action_ledger['executed'].append({'name':name,'args':dict(args),'result':result})
            self.last_meaningful_vector_change_at=time.monotonic()
            self.emit('tool',{'name':name,'args':args,'result':result})
            return result
        except Exception as exc:
            self.last_action_ledger['failed'].append({'name':name,'args':dict(args),'error':str(exc)})
            return {'ok':False,'error':str(exc)}
    cls._execute_tool=action
    verify=cls._verified_control
    def verified(self,name,args,result):
        if name!=PULSE_TOOL:return verify(self,name,args,result)
        if not result.get('ok') or result.get('error'):return False
        accepted=result.get('accepted') or {};settings=accepted.get('settings') or {}
        actual=(((result.get('state') or {}).get('instance_pulses') or {}).get('targets') or {}).get('secondary',{}).get('settings') or {}
        return bool(accepted.get('target')=='secondary' and settings and settings==actual and all(settings.get(k)==v for k,v in args.items()))
    cls._verified_control=verified
    confirmation=cls._grounded_confirmation
    def receipt(self,ledger=None):
        current=self.last_action_ledger if ledger is None else ledger
        items=current.get('executed') or []
        if items and items[-1].get('name')==PULSE_TOOL and self._verified_control(PULSE_TOOL,items[-1].get('args') or {},items[-1].get('result') or {}):
            settings=items[-1]['result']['accepted']['settings']
            if settings['mode']=='Follow Vector':text='I’ve returned the secondary pulse to following Vector unchanged.'
            else:
                changed=[k for k in ('rate_adjust','width_adjust','rise_adjust') if k in items[-1]['args']]
                labels={'rate_adjust':'rate','width_adjust':'width','rise_adjust':'rise'}
                detail=', '.join(f"{labels[k]} {settings[k]:+g}%" for k in changed)
                text='I’ve adjusted the secondary pulse'+(' — '+detail if detail else '')+', while keeping it linked to Vector.'
        else:text=confirmation(self,ledger)
        if text.startswith('Done. '):text=text[6:]
        if not items or current.get('failed'):return text
        if getattr(self,'receipt_ledger',None) is not current:
            self.receipt_ledger=current;self.receipt_variant=(getattr(self,'receipt_variant',-1)+1)%4
        prefix=('', 'For this passage, ', 'This time, ', 'Now, ')[self.receipt_variant]
        return prefix+(text[0].lower()+text[1:] if prefix and text else text)
    cls._grounded_confirmation=receipt
    # Frequent narration has its own no-tool path, separate from control cadence.
    tick=cls.proactive_tick
    def proactive(self):
        if time.monotonic()-self.last_conversation_activity_at<15:return
        tick(self)
        if not self.cfg.get('frequent_narration',True) or not getattr(self,'interactive_listening_started',False):return
        if self.current_state!='READY' or self.recording or self.proactive_inflight:return
        if any(getattr(self,k,False) for k in ('vector_autonomous_held','modulation_held','conducted_session_held')) or getattr(self,'session_finish_stage',''):return
        now=time.monotonic();interval=max(25,float(self.cfg.get('narration_interval_seconds',35)))
        if now-getattr(self,'last_narration_at',0)<interval or now-self.last_conversation_activity_at<15:return
        if now<getattr(self,'narration_pause_until',0):return
        if gw.SESSION_MODE=='vector' and str((self.last_live_state or {}).get('engine_state','')).lower()!='running':return
        with self.proactive_lock:
            if self.proactive_inflight:return
            self.proactive_inflight=True
        self.last_narration_at=now
        def narrate():
            self.director_thread.generation=self.current_voice_generation()
            if not hasattr(self,'dialogue_thread'):self.dialogue_thread=threading.local()
            self.dialogue_thread.conversation_only=True
            try:
                if self._autonomous_interrupted():return
                self.reset_action_ledger()
                self.set_state('THINKING')
                live=self.live_context()
                prompt='Continue the current conversational thread with a developed spoken observation or continuation. Fewer quiet beats. A follow-up question is optional; do not repeat an unanswered question. No control changes or proposals. Never invent user feelings or upcoming script events.'
                msg=self.ollama_chat([{'role':'system','content':self.system_prompt+'\nREAD-ONLY CURRENT STATE:\n'+live}]+self.history[-8:]+[{'role':'user','content':prompt}],None,phase='dialogue-narration')
                reply=self._finalize_reply(msg.get('content') or '',fallback='')
                if reply and not self._autonomous_interrupted():
                    self.history.append({'role':'assistant','content':reply});self.trim_history()
                    reply=self._publish_reply(reply)
                    self.enqueue_voice(reply,gw.Timings(),voice_id=self.next_voice_tx('NARRATION'))
            except Exception as exc:gw.log('Dialogue narration skipped: '+str(exc))
            finally:
                self.dialogue_thread.conversation_only=False
                if self.current_state=='THINKING' and not self._autonomous_interrupted():self.set_state('READY')
                self.director_thread.generation=None;self.proactive_inflight=False
        threading.Thread(target=narrate,daemon=True,name='DialogueNarration').start()
    cls.proactive_tick=proactive


def add_panel(app,save_config):
    from tkinter import ttk
    row=ttk.Frame(app.root,padding=(8,3));row.pack(fill='x')
    enabled=app.tk.BooleanVar(value=app.cfg.get('frequent_narration',True))
    def changed():
        app.cfg['frequent_narration']=enabled.get()
        if enabled.get():app.core.narration_pause_until=0
        save_config(app.cfg)
    ttk.Checkbutton(row,text='Frequent narration',variable=enabled,command=changed).pack(side='left')
    ttk.Label(row,text='Continues the topic between replies; narration does not change settings.').pack(side='left',padx=8)
