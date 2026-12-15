"""2026-12-13: the Conversation tab shows her lines as 'Gwendolyn: ...' (the persona) instead of the
voice profile's name ('Natasha: ...'). Display only: her prompts and voice are unchanged."""
PERSONA='Gwendolyn'

def relabel(text,voice_name,persona=PERSONA):
    prefix=f'{voice_name}: '
    return persona+': '+text[len(prefix):] if voice_name and text.startswith(prefix) else text

def install(gw,log=print):
    original=gw.App.append
    if getattr(original,'_persona_label',False):return
    def append(self,tag,text):
        if tag=='gw':
            try:text=relabel(text,self.core.director_name())
            except Exception:pass
        return original(self,tag,text)
    append._persona_label=True
    gw.App.append=append
    log('PATCH persona_label installed: Conversation tab shows her lines as Gwendolyn')
