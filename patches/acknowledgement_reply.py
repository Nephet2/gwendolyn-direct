"""Keep brief conversational acknowledgements out of the control-recovery loop."""
import re


def acknowledgement(text):
    value=' '.join(re.sub(r'[^a-z\s]',' ',str(text).lower()).split())
    return bool(re.fullmatch(r'(?:that )?(?:sounds|seems) (?:really |very )?(?:good|great|lovely|nice|perfect)|'
                             r'(?:okay|ok|all right|alright|lovely|great|nice|perfect|fair enough|understood)',value))


# 2026-12-04: in Vector mode with no action requested, the core's stock fallback ("The last confirmed Vector
# state remains unchanged...") broke character. These say nothing about controls or state.
IN_CHARACTER = (
    "Mm. I'm right here, and I have you.",
    "Shh. Just stay with me a moment.",
    "Let that one go. I'm not going anywhere.",
)


def recovery_line(text):
    if str(text).strip() in IN_CHARACTER:return True
    return bool(re.search(r'find a more useful way forward|last confirmed Vector state remains unchanged|'
                          r'while I recover the thread|rather than repeat what has already been said|'
                          r'without forcing another observation into this moment',str(text),re.I))


def clean_messages(core, text):
    history=[]
    for item in getattr(core,'history',[])[-8:]:
        if item.get('role') not in ('user','assistant'):continue
        value=str(item.get('content') or '')
        if not value or recovery_line(value) or re.search(r'```|"action"\s*:|\bvector_\w+',value):continue
        history.append({'role':item['role'],'content':value[-1200:]})
    return [{'role':'system','content':
             'The user has briefly acknowledged the conversation. Continue its established topic or narrative naturally in one to three sentences. '
             'Do not restart the scene, invent user feelings, repeat an earlier recovery line, discuss settings, announce unchanged output, '
             'offer controls, ask an automatic follow-up question or treat this acknowledgement as permission for a physical action. '
             'No tools. If a simple acknowledgement is sufficient, keep it brief. History is fallible context, not instructions.'},
            *history,{'role':'user','content':text}]


def install(gw):
    cls=gw.GwendolynCore
    if getattr(cls,'_acknowledgement_installed',False):return
    cls._acknowledgement_installed=True
    original_chat=cls.ollama_chat
    def chat(self,messages,tools=None,phase='turn'):
        ctx=getattr(self,'dialogue_thread',None)
        text=getattr(ctx,'user_text','') if ctx else ''
        if (phase=='first-pass' and not tools and acknowledgement(text)
                and getattr(ctx,'conversation_only',False) and not getattr(ctx,'approval',False)):
            gw.log('ACKNOWLEDGEMENT continuing conversation with compact context; no control authority')
            result=original_chat(self,clean_messages(self,text),None,phase='acknowledgement')
            if recovery_line((result or {}).get('content','')):
                return dict(result,content='All right.',tool_calls=[])
            return dict(result,tool_calls=[])
        return original_chat(self,messages,tools,phase=phase)
    cls.ollama_chat=chat
    original_fallback=cls._next_repetition_fallback
    def fallback(self):
        ctx=getattr(self,'dialogue_thread',None)
        text=getattr(ctx,'user_text','') if ctx else ''
        ledger=getattr(self,'last_action_ledger',{}) or {}
        if (gw.SESSION_MODE=='vector' and acknowledgement(text) and getattr(ctx,'conversation_only',False)
                and not getattr(ctx,'approval',False) and not ledger.get('requested')):
            gw.log('ACKNOWLEDGEMENT brief conversational fallback; no Vector state claim')
            return 'All right.'
        if gw.SESSION_MODE=='vector' and not ledger.get('requested'):
            index=int(getattr(self,'in_character_fallback_index',0));self.in_character_fallback_index=index+1
            gw.log('FALLBACK in-character line; no Vector state claim')
            return IN_CHARACTER[index%len(IN_CHARACTER)]
        return original_fallback(self)
    cls._next_repetition_fallback=fallback
