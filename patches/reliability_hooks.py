"""Session-only approval repair and content-free timing diagnostics."""
import json,re,threading,time
from pathlib import Path
RUN=None
LOCK=threading.Lock()
SEMANTIC_OFFERS={'vector_set_texture','vector_set_variation','vector_set_top_focus','vector_set_bottom_focus','vector_set_targeting'}

def explicit_choice(text):
    """Only a complete, affirmative command naming one unambiguous choice."""
    t=re.sub(r"let['’]s",'let us',str(text).lower())
    t=' '.join(re.sub(r'[^a-z\s]',' ',t).split())
    match=re.fullmatch(r'(?:(?:please|can you|could you|would you|let us) )?(?:set|switch|change|move|go|use|make)(?: (?:the )?(variation|variety|texture)| it)? (?:to )?(?:a |an )?(still|subtle|normal|lively|wild|smoothest|smooth|roughest|rough)(?: (variation|variety|texture))?(?: please)?',t)
    if not match:return None
    before,value,after=match.groups()
    if before and after and before!=after:return None
    dimension=before or after
    if value in ('still','subtle','lively','wild') and dimension!='texture':
        return 'vector_set_variation',{'variation':value.title()}
    if value in ('smoothest','smooth','roughest','rough') and dimension not in ('variation','variety'):
        return 'vector_set_texture',{'texture':value.title()}
    if value=='normal' and dimension:
        return ('vector_set_texture',{'texture':'Normal'}) if dimension=='texture' else ('vector_set_variation',{'variation':'Normal'})
    return None

def record(event,**fields):
    if RUN is None:return
    try:
        with LOCK:
            path=RUN/'reliability.jsonl'
            if path.exists() and path.stat().st_size>2_000_000:
                path.replace(RUN/'reliability.previous.jsonl')
            with path.open('a',encoding='utf-8') as f:
                f.write(json.dumps(dict(at=time.time(),event=event,**fields))+'\n')
    except OSError:pass

def exact_pending(core,text,gw,now=None):
    """Bind a short affirmative to one recent, published, executable offer."""
    normalized=' '.join(re.sub(r'[^a-z\s]',' ',text.lower()).split())
    if not re.fullmatch(r'(?:yes|yes please|please do|yes do it|yes please do|do it|go ahead|please proceed|proceed|sounds good|that sounds good|sounds great|that sounds great)',normalized):return False
    action=getattr(core,'pending_proposal_action',None)
    proposal=getattr(core,'pending_proposal_text','')
    age=(time.monotonic() if now is None else now)-getattr(core,'pending_proposal_at',0)
    if not action or not 0<=age<=90:return False
    # Named semantic offers must exactly identify their stored action.
    # Generic intensity/tempo offers remain outside this approval repair.
    if action[0] not in SEMANTIC_OFFERS:return False
    expected=core._safe_proposal_phrase(action)
    if proposal.count('?')!=1:return False
    explicit_close=bool(re.search(r"(?:shall i (?:do|apply|make) (?:that|this)|would you like me to (?:do|apply|make) (?:that|this)|shall we (?:do|apply) (?:that|this))\?\s*$",proposal,re.I))
    if proposal!=expected and not explicit_close:return False
    multiple=getattr(core,'_proposal_mentions_multiple_actions',lambda value:False)
    if multiple(proposal):return False
    history=getattr(core,'history',[])
    if not history or history[-1].get('role')!='assistant' or history[-1].get('content')!=proposal:return False
    parsed=gw.direct_vector_action(proposal,vector_stopped=False)
    return parsed==action

def unsupported_claim(text):
    return bool(re.search(r'\b(?:vector|texture|variation|focus|targeting|signal|heartbeat|pulse)\b',text,re.I) and re.search(r"\b(?:by (?:injecting|adding|shifting|changing|narrowing|widening|moving)|we[’']ve (?:created|changed|added|shifted|injected)|we have (?:created|changed|added|shifted|injected))\b",text,re.I))

def semantic_receipt(core,ledger=None):
    ledger=core.last_action_ledger if ledger is None else ledger
    items=(ledger or {}).get('executed') or []
    if not items or items[-1].get('name') not in SEMANTIC_OFFERS:return None
    item=items[-1];name=item['name'];args=item.get('args') or {};result=item.get('result') or {}
    if result.get('noop'):
        return 'Vector reported that setting was already active; no new change was requested.'
    accepted=result.get('accepted')
    if not result.get('ok') or result.get('error') or (isinstance(accepted,dict) and (accepted.get('ok') is False or accepted.get('error'))):
        return "Vector didn't accept that request; I can't confirm a change."
    if not core._verified_control(name,args,result):
        return "Vector accepted the request, but I couldn't confirm the resulting setting."
    labels={'vector_set_variation':('variation','variation'),'vector_set_texture':('texture','texture'),'vector_set_top_focus':('top focus','top_focus'),'vector_set_bottom_focus':('bottom focus','bottom_focus'),'vector_set_targeting':('targeting pattern','preset')}
    label,key=labels[name]
    return f"I've set the {label} to {args.get(key)}."

def finish_readback(core,name,args,result,timeout=2,clock=time.monotonic,pause=time.sleep):
    """Read-only retry after an acknowledged action; never resend a command."""
    if name not in SEMANTIC_OFFERS or not result.get('ok') or result.get('noop') or result.get('error'):return result
    accepted=result.get('accepted')
    if isinstance(accepted,dict) and (accepted.get('ok') is False or accepted.get('error')):return result
    deadline=clock()+timeout
    while not core._verified_control(name,args,result) and clock()<deadline:
        try:
            state=core._refresh_authoritative_state(timeout=min(.35,max(.05,deadline-clock())))
            result=dict(result,state=state)
        except Exception:pass
        if core._verified_control(name,args,result):break
        pause(min(.1,max(0,deadline-clock())))
    for item in reversed((core.last_action_ledger or {}).get('executed') or []):
        if item.get('name')==name and item.get('args')==args:
            item['result']=result;break
    return result

def install(gw,run):
    global RUN
    RUN=Path(run)
    import dialogue_policy
    original_intent=dialogue_policy.control_intent
    dialogue_policy.control_intent=lambda text:explicit_choice(text) is not None or original_intent(text)
    original_parse=gw.direct_vector_action
    gw.direct_vector_action=lambda text,vector_stopped=False:explicit_choice(text) or original_parse(text,vector_stopped=vector_stopped)
    original_pending=dialogue_policy.pending_approval
    def pending(core,text):
        accepted=original_pending(core,text) or exact_pending(core,text,gw)
        record('approval_check',accepted=accepted,pending=bool(getattr(core,'pending_proposal_action',None)))
        return accepted
    dialogue_policy.pending_approval=pending
    cls=gw.GwendolynCore
    original_effective=cls.effective_director_profile
    def effective(self):
        profile=original_effective(self)
        for key in ('speech_verbosity','question_frequency'):
            if key in self.profile:profile[key]=self.profile[key]
        return profile
    cls.effective_director_profile=effective
    original_chat=cls.ollama_chat
    def chat(self,messages,tools=None,phase='turn'):
        if phase in ('first-pass','post-tool','grounding-rewrite','empty-response-retry'):
            profile=self.effective_director_profile()
            try:frequency=max(1,min(5,int(float(profile.get('question_frequency',3)))))
            except (ValueError,TypeError):frequency=3
            note='CURRENT USER DELIVERY CONTROLS: '+gw.verbosity_instruction(profile)
            if frequency<=2:
                interval=4 if frequency==1 else 2
                recent=[m for m in self.history if m.get('role')=='assistant'][-interval:]
                question_recent=any('?' in str(m.get('content','')) for m in recent)
                note+=' Finish observations and video/signal analogies as complete statements. Do not routinely append a question, a choice, or an invitation to keep talking.'
                note+=(' A question appeared recently; end this conversational reply with a statement.' if question_recent else ' A specific useful question is optional, never required.')
                note+=' Necessary clarification and explicit approval for a proposed control action remain exceptions. Never omit required approval or treat silence as consent. Do not invent a control proposal just to end with a question.'
            messages=list(messages)+[{'role':'system','content':note}]
        return original_chat(self,messages,tools,phase=phase)
    cls.ollama_chat=chat
    original_transcribe=cls.transcribe
    old_claim=cls._contains_unexecuted_action_claim
    cls._contains_unexecuted_action_claim=staticmethod(lambda text:old_claim(text) or unsupported_claim(text))
    original_rewrite=cls._rewrite_unsupported_execution
    def rewrite(self,draft,messages,pending_action=None):
        receipt=semantic_receipt(self)
        if receipt is not None:
            record('receipt_preserved_in_grounding')
            return receipt
        reply=original_rewrite(self,draft,messages,pending_action)
        if self._contains_unexecuted_action_claim(reply):
            record('unsupported_claim_blocked')
            return self._safe_proposal_phrase(pending_action) if pending_action else "I haven't confirmed a change in Vector, so I can't say that it happened."
        return reply
    cls._rewrite_unsupported_execution=rewrite
    def transcribe(self,audio):
        started=time.perf_counter()
        try:
            text=original_transcribe(self,audio)
            record('recognition',seconds=time.perf_counter()-started,audio_seconds=len(audio)/16000,recognized=bool(text))
            if not text:self.emit('log','No speech recognized. Please repeat, or use push-to-talk.')
            return text
        except Exception:
            record('recognition_error',seconds=time.perf_counter()-started)
            raise
    cls.transcribe=transcribe
    original_execute=cls.execute_tool
    def execute(self,name,args):
        started=time.perf_counter()
        result=original_execute(self,name,args)
        result=finish_readback(self,name,args,result)
        # Existing capability/authority/hold and readback checks still own execution.
        verified=self._verified_control(name,args,result) if name in SEMANTIC_OFFERS else None
        record('tool_receipt',tool=name,ok=bool(result.get('ok')),verified=verified,seconds=time.perf_counter()-started)
        return result
    cls.execute_tool=execute
    original_confirm=cls._grounded_confirmation
    def confirm(self,ledger=None):
        receipt=semantic_receipt(self,ledger)
        if receipt is not None:return receipt
        return original_confirm(self,ledger)
    cls._grounded_confirmation=confirm
    original_finalize=cls._finalize_reply
    def finalize(self,text,fallback=None,max_chars=None):
        receipt=semantic_receipt(self)
        # A tool-looking object in prose is never an executed command. Do not
        # speak its fabricated success sentence after dropping the code fence.
        if re.search(r'"(?:action|action_input|tool_calls)"\s*:',str(text)) and re.search(r'\bvector_\w+',str(text)):
            record('spoken_tool_json_blocked',verified_receipt=receipt is not None)
            return receipt or "I haven't confirmed a change in Vector."
        # Only our exact factual receipt bypasses creative repetition rewriting.
        # Other conversation still goes through the original finalizer.
        if receipt is not None and str(text).strip()==receipt:return receipt
        return original_finalize(self,text,fallback=fallback,max_chars=max_chars)
    cls._finalize_reply=finalize
    original_init=cls.__init__
    def init(self,*args,**kwargs):
        original_init(self,*args,**kwargs)
        # This dictionary is the owned session copy, never the production config.
        self.cfg.setdefault('tts_backends',{}).setdefault('pocket',{})['response_format']='pcm'
        self.cfg['interactive_buffered_streaming']=True
        self.cfg['interactive_priming_ms']=960
        record('runtime_ready',voice='pocket-pcm',idle_onset_ms=120,reply_onset_ms=400,priming_ms=960)
    cls.__init__=init
