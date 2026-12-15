"""Explicit media requests only; independent of every signal-control service."""
import asyncio
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qs, parse_qsl, urlencode, quote
from harness_search import HarnessSearch
from conversational_search import SEARCH_TOOL


def validate_web_url(url):
    if not isinstance(url,str) or len(url)>4096 or any(c.isspace() or ord(c)<32 for c in url):
        raise ValueError('Invalid video URL')
    p=urlsplit(url)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):
        raise ValueError('Use an HTTPS video URL without embedded credentials')
    if p.hostname.lower() in {'localhost','127.0.0.1','::1'} or '\\' in url:
        raise ValueError('Use a public video page URL')
    return url


def is_youtube_video(url):
    try: p=urlsplit(validate_web_url(url))
    except ValueError: return False
    if p.hostname.lower() in {'youtube.com','www.youtube.com','m.youtube.com'}:
        return p.path=='/watch' and bool(re.fullmatch(r'[A-Za-z0-9_-]{11}',parse_qs(p.query).get('v',[''])[0]))
    return p.hostname.lower()=='youtu.be' and bool(re.fullmatch(r'/[A-Za-z0-9_-]{11}',p.path))


def open_target(target, *, local=False, launch=None):
    # os.startfile passes a single target to Windows, never through a shell.
    if local:
        path=Path(target)
        if not path.is_absolute() or not path.is_file() or path.suffix.lower() not in {'.mp4','.mkv','.webm','.mov','.avi','.m4v'}:
            raise ValueError('Provide an existing local video file')
        target=str(path.resolve())
    else: target=validate_web_url(target)
    (launch or os.startfile)(target)
    return {'opened':True,'target':target,'playback_verified':False}


class MediaConversation:
    def __init__(self,adapter_factory=HarnessSearch,launch=None,browser=None):
        self.adapter_factory=adapter_factory
        self.launch=launch
        if browser is None and launch is None:
            from browser_control import BrowserController
            browser=BrowserController()
        self.browser=browser
        self.busy=threading.Lock()
        self.last_query=None

    @staticmethod
    def accepts(text):
        # Let the original emergency/control branch handle mixed stop requests.
        if re.search(r'\b(?:stop|neutral|neutralise|neutralize|shutdown|shut down|turn off)\b.{0,45}\b(?:signal lab|vector|restim)\b',text,re.I):
            return False
        return bool(re.search(r'\b(?:open|play|player|watch|launch)\b.{0,100}\b(?:video|movie|clip|youtube|song|music|https?)\b',text,re.I))

    @staticmethod
    def browser_reply(receipt):
        if receipt.get('playing') and receipt.get('evidence'):
            return 'The video is playing: '+(receipt.get('title') or 'the selected video')+'. I verified that its playback time is advancing.\n\n'+receipt.get('url','')
        if receipt.get('opened'):
            return 'I opened the browser page, but have not confirmed that the selected video is playing. '+receipt.get('reason','You may need to press Play.')+'\n\n'+receipt.get('url','')
        return 'I could not confirm the browser action: '+receipt.get('error','No successful result was returned')+'.'

    def answer(self,text,chat):
        if not self.busy.acquire(False): return 'A video-opening request is already running.'
        try:
            local=re.search(r'"([A-Za-z]:[\\/][^"]+\.(?:mp4|mkv|webm|mov|avi|m4v))"',text,re.I)
            supplied=re.search(r'https://[^\s<>"\']+',text)
            if local:
                receipt=open_target(local.group(1),local=True,launch=self.launch)
                return 'Windows accepted the request to open the local video in your default player. I have not verified playback.'
            if supplied:
                target=supplied.group(0).rstrip('.,;!?)')
                if self.browser is not None and is_youtube_video(target):
                    if urlsplit(target).hostname.lower()=='youtu.be':
                        target='https://www.youtube.com/watch?v='+urlsplit(target).path.lstrip('/')
                    return self.browser_reply(self.browser.play(url=target))
                receipt=open_target(target,launch=self.launch)
                return 'Windows accepted the request to open the video page in your browser. You may need to press Play.\n\n'+receipt['target']
            # Topic planning may choose a song when explicitly asked. Its only
            # output is a search query: generated URLs are never executed.
            previous=self.last_query or ''
            prompt=[{'role':'system','content':
                'Choose one YouTube video search query for the explicit user request and call web_search. '
                'If asked to pick music, choose a SPECIFIC artist and track and put both names in the query. For example: Ludovico Einaudi Experience official YouTube video. Never search for generic phrases such as popular mainstream instrumental song. '
                'Previous media search, if any: '+previous+'. Use it only for an unambiguous follow-up. '
                'Search for official uploads when possible. Do not output URLs or claim anything was opened. '
                'This task has no signal controls.'}, {'role':'user','content':text}]
            assistant=chat(prompt,[SEARCH_TOOL],phase='media-search-plan')
            calls=assistant.get('tool_calls') or []
            if not calls: return 'Please name a video or song, or provide its HTTPS URL or a quoted local video-file path.'
            fn=calls[0].get('function') or {}
            if fn.get('name')!='web_search': return 'The video request rejected an unsupported tool.'
            args=fn.get('arguments') or {}
            if isinstance(args,str):args=json.loads(args)
            query=args.get('query') if isinstance(args,dict) else None
            if not isinstance(query,str) or not query.strip() or len(query)>1000: raise ValueError('Invalid video search query')
            if re.search(r'\b(?:pick|choose|you decide)\b',text,re.I) and re.search(r'\b(?:popular|mainstream|instrumental song|random song|any song)\b',query,re.I):
                query='Ludovico Einaudi Experience official YouTube video'
            if 'youtube' not in query.lower(): query+=' YouTube video'
            self.last_query=query
            if self.browser is not None:
                return self.browser_reply(self.browser.play(query=query))
            results=asyncio.run(self.adapter_factory().web_search(query,max_results=8,timeout_ms=30000))
            candidate=next((s for s in results.get('sources',[]) if is_youtube_video(s.get('url'))),None)
            if candidate:
                url=candidate['url']
                p=urlsplit(url)
                if p.hostname.lower()!='youtu.be':
                    params=dict(parse_qsl(p.query));params['autoplay']='1'
                    url=urlunsplit(p._replace(query=urlencode(params)))
                receipt=open_target(url,launch=self.launch)
                title=candidate.get('title') or 'the returned YouTube video'
                return 'Windows accepted the request to open '+title+'. Playback has not been verified; you may need to press Play.\n\n'+receipt['target']
            # The search page is a deterministic browser destination, not an
            # invented video or a claim that a particular result was verified.
            url='https://www.youtube.com/results?search_query='+quote(query)
            receipt=open_target(url,launch=self.launch)
            return 'The search did not return a direct YouTube video URL. I opened YouTube search results instead; choose a video there.\n\n'+receipt['target']
        except Exception:
            return 'I could not open the video request. No successful opening has been confirmed.'
        finally: self.busy.release()

