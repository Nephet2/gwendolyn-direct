"""Optional shared observational context; absence never blocks conversation."""
import json
from urllib.request import urlopen

def physiology_context():
    try:
        with urlopen('http://127.0.0.1:8787/v1/trends',timeout=.35) as response:
            data=json.loads(response.read(16384))
        if not any(data.get(k,{}).get('available') for k in ('heart_rate','respiration_rate')):return ''
        return '\n\nOBSERVED PHYSIOLOGY TRENDS: '+json.dumps(data,separators=(',',':'))+(
            '\nUse selectively for natural conversation, alongside script context and the user’s words. '
            'Prefer trends over instantaneous numbers. Respiration is estimated from beat timing. '
            'Short missing periods do not prove breathing stopped; respect age and availability. '
            'You may ask how the user feels or propose a tempo change. These observations do not establish '
            'struggling, relaxation, arousal, or any other subjective state, and do not authorize tool calls '
            'or output changes. Follow the existing user approval and control rules.')
    except Exception:return ''
