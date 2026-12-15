"""Bounded CDP task using a dedicated Gwendolyn browser profile."""
import json,subprocess,tempfile
from pathlib import Path
class BrowserController:
 def play(self,*,query=None,url=None):
  root=Path(__file__).resolve().parent
  config=json.loads((root/'browser-runtime.json').read_text(encoding='utf-8'))
  with tempfile.TemporaryDirectory(prefix='gwendolyn-browser-task-') as folder:
   request=Path(folder)/'request.json';response=Path(folder)/'response.json'
   request.write_text(json.dumps({'query':query,'url':url,'resolveOnly':config.get('browser')=='firefox' and config.get('firefoxMode')=='normal'}),encoding='utf-8')
   try:
    subprocess.run([config['node'],str(root/('firefox-driver.cjs' if config.get('browser')=='firefox' else 'browser-driver.cjs')),str(request),str(response)],
      stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
      timeout=150,creationflags=0x08000000)
    if not response.exists():return {'opened':False,'playing':False,'error':'Browser driver returned no receipt'}
    receipt=json.loads(response.read_text(encoding='utf-8'))
    if receipt.get('resolved') and config.get('firefoxMode')=='normal':
     from urllib.parse import urlsplit,parse_qs
     import re
     target=receipt.get('url','');parsed=urlsplit(target)
     if parsed.scheme!='https' or parsed.hostname!='www.youtube.com' or parsed.path!='/watch' or not re.fullmatch(r'[A-Za-z0-9_-]{11}',parse_qs(parsed.query).get('v',[''])[0]):
      return {'opened':False,'playing':False,'error':'No validated YouTube video URL was returned'}
     # Use ordinary Firefox, without a profile override or remote-control flags.
     subprocess.Popen([config['firefox'],'-new-tab',target],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
     return {'opened':True,'playing':False,'url':target,'reason':'The selected video was handed to your ordinary Firefox window. Press Play if needed; playback is unverified.','browser':'Firefox'}
    return receipt
   except subprocess.TimeoutExpired:return {'opened':False,'playing':False,'error':'Browser task timed out; playback is unverified'}

