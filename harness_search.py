"""Isolated asynchronous adapter for the shipped Harness search provider."""
import asyncio, json, os, tempfile, uuid
from pathlib import Path

class HarnessSearch:
    def __init__(self, installation=None):
        self.installation = Path(installation or Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'DeepSeek Harness')
        self.lock = asyncio.Lock()

    async def web_search(self, query, *, max_results=8, timeout_ms=30000):
        if not isinstance(query,str) or not query.strip() or len(query)>4096:
            raise ValueError('query must contain 1–4096 characters')
        if type(max_results) is not int or not 1<=max_results<=20:
            raise ValueError('max_results must be 1–20')
        if type(timeout_ms) is not int or not 1<=timeout_ms<=120000:
            raise ValueError('timeout_ms must be 1–120000')
        async with self.lock:
            env = dict(os.environ, ELECTRON_RUN_AS_NODE='1',
                       DSH_ADAPTER_ASAR=str(self.installation / 'resources' / 'app.asar'))
            with tempfile.TemporaryDirectory(prefix='gwendolyn-search-') as directory:
                folder=Path(directory)
                identifier=uuid.uuid4().hex
                request=folder/'request.json'; response=folder/'response.json'
                request.write_text(json.dumps(dict(id=identifier,query=query,maxResults=max_results,timeoutMs=timeout_ms)),encoding='utf-8')
                process=await asyncio.create_subprocess_exec(
                    str(self.installation/'DeepSeek Harness.exe'),'--expose-internals',
                    str(Path(__file__).with_name('search-worker.mjs')),
                    '--request-file',str(request),'--response-file',str(response),
                    stdin=asyncio.subprocess.DEVNULL,stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,env=env,
                    creationflags=0x08000000 if os.name=='nt' else 0)
                try:
                    await asyncio.wait_for(process.wait(),timeout_ms/1000+5)
                    if not response.exists():
                        raise RuntimeError(f'Harness worker exited without response (exit {process.returncode})')
                    reply=json.loads(response.read_text(encoding='utf-8'))
                    if reply.get('id')!=identifier: raise RuntimeError('Search correlation mismatch')
                    if 'error' in reply:
                        raise RuntimeError(f"{reply['error'].get('code')}: {reply['error'].get('message','')}")
                    return reply['result']
                finally:
                    if process.returncode is None:
                        process.kill()
                        await process.wait()
