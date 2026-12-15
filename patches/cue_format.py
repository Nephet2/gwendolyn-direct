"""cue_format (2026-12-12): her intensity cue as one strict JSON object.

The 2026-12-12 model A/B (runs/20261212-161624, arm vector_care) showed StyleTune writing the
signal-level-cue reply as strict JSON 1/17 times, fenced 12/17 (parse_shape's brace search still
reads those) and invalid 4/17: plain prose, or broken JSON such as '},\\n of "prostate"'. Those 4
were lost intensity changes. This patch sends a JSON schema with that one request, so llama-server
compiles it to a grammar and the model can only produce the object the cue prompt asks for. The
prompt, the parser and every other phase are unchanged.

Install after vector_band (it decides the Primary-only profile). Vector only: keys primary/prostate.
"""
import contextlib
import copy
import threading

TAG = 'PATCH cue_format'
PHASE = 'signal-level-cue'
DIRECTIONS = ['up', 'down', 'same']
STRENGTHS = ['touch', 'noticeably', 'fully']
REASONS = ['attention', 'contrast', 'control', 'settled', 'too good']
_LOCAL = threading.local()


def schema_for(keys, restricted=False):
    """The cue prompt's object as a JSON schema, properties in the prompt's order."""
    lane = {'type': 'object',
            'properties': {'direction': {'type': 'string', 'enum': list(DIRECTIONS)},
                           'strength': {'type': 'string', 'enum': list(STRENGTHS)}},
            'required': ['direction', 'strength'], 'additionalProperties': False}
    reasons = [r for r in REASONS if not (restricted and r == 'contrast')]
    properties = {'move': {'type': 'string', 'enum': ['change', 'none']}}
    for key in keys:
        properties[key] = copy.deepcopy(lane)
    properties['reason'] = {'type': 'string', 'enum': reasons}
    properties['line'] = {'type': 'string', 'minLength': 1}
    return {'type': 'object', 'properties': properties, 'required': list(properties),
            'additionalProperties': False}


@contextlib.contextmanager
def expecting(schema, backend='openai'):
    """While inside, chat requests from this thread carry `schema`."""
    previous = getattr(_LOCAL, 'schema', None)
    _LOCAL.schema = (schema, backend)
    try:
        yield
    finally:
        _LOCAL.schema = previous


def with_schema(body, schema, backend):
    body = dict(body)
    if backend == 'openai':
        body['response_format'] = {'type': 'json_schema',
                                   'json_schema': {'name': 'level_cue', 'strict': True, 'schema': schema}}
    else:
        body['format'] = schema
    return body


def _vector_keys(core):
    import vector_band
    return ('primary',) if vector_band._restricted(core) else ('primary', 'prostate')


def _vector_restricted(core):
    import vector_band
    return vector_band._restricted(core)


def install(gw, log=print, requests_module=None, keys=None, restricted=None):
    """Wrap requests.Session.post (adds the schema while a cue request is out) and
    GwendolynCore.ollama_chat (marks the cue request). Returns the names."""
    if requests_module is None:
        import requests as requests_module
    keys = keys or _vector_keys
    restricted = restricted or _vector_restricted
    session = requests_module.Session
    if not getattr(session.post, '_cue_format', False):
        post = session.post

        def schema_post(self, url, *args, **kwargs):
            active = getattr(_LOCAL, 'schema', None)
            if active and isinstance(kwargs.get('json'), dict) and 'messages' in kwargs['json']:
                kwargs['json'] = with_schema(kwargs['json'], *active)
            return post(self, url, *args, **kwargs)
        schema_post._cue_format = True
        session.post = schema_post

    cls = gw.GwendolynCore
    if not getattr(cls.ollama_chat, '_cue_format', False):
        chat = cls.ollama_chat

        def ollama_chat(self, messages, tools=None, phase='turn'):
            if phase != PHASE or tools:
                return chat(self, messages, tools, phase=phase)
            backend = 'openai'
            try:
                backend = self._llm_backend()
            except Exception:
                pass
            schema = schema_for(keys(self), restricted=restricted(self))
            with expecting(schema, backend):
                return chat(self, messages, tools, phase=phase)
        ollama_chat._cue_format = True
        cls.ollama_chat = ollama_chat
        log(f'{TAG} installed: {PHASE} requests carry a JSON schema')
    return ['cue_format']
