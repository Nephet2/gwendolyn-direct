"""Hooks for Gwendolyn's existing memory UI and conversational prompt."""
import re
import sys
import uuid
from continuity_memory import ContinuityStore, clean, terms


class ContinuityMixin:
    def _continuity_enabled(self):
        return bool(getattr(self, 'cfg', {}).get('persistent_memory_enabled', True)
                    and getattr(self, 'cfg', {}).get('rich_continuity_enabled', True)
                    and getattr(self, 'continuity', None) is not None)

    def init_continuity(self, path):
        self.continuity_session_id = 'ctx-session-' + uuid.uuid4().hex[:12]
        self.continuity_query = ''
        self.continuity_error = ''
        try:
            self.continuity = ContinuityStore(path)
        except Exception as exc:
            self.continuity = None
            self.continuity_error = str(exc)

    def _continuity_refresh(self):
        self.system_prompt = self.build_effective_system_prompt()
        self.emit('memory_changed', None)

    def _continuity_superseded_preferences(self):
        superseded = {clean(x['text']).casefold() for x in self.continuity.rows() if x['status'] == 'superseded'}
        if not superseded:
            return
        with self.memory_lock:
            changed = False
            for item in self.memory.get('preferences', []):
                if item.get('status') in ('learned', 'pinned') and clean(item.get('text')).casefold() in superseded:
                    item['status'] = 'superseded'
                    changed = True
            if changed:
                self._save_memory_and_refresh()

    def continuity_user(self, text):
        if not self._continuity_enabled():
            return
        try:
            self.continuity_query = clean(text, 400)
            module = sys.modules[type(self).__module__]
            self.continuity.record(self.continuity_session_id, module.SESSION_MODE,
                                   self.director_voice_key(), 'user', text)
            self._continuity_superseded_preferences()
            self._continuity_refresh()
        except Exception as exc:
            self.emit('error', 'Continuity checkpoint could not be saved: ' + str(exc))

    def continuity_assistant(self, text):
        if not self._continuity_enabled() or not text:
            return
        try:
            module = sys.modules[type(self).__module__]
            self.continuity.record(self.continuity_session_id, module.SESSION_MODE,
                                   self.director_voice_key(), 'assistant', text)
            self.emit('memory_changed', None)
        except Exception as exc:
            self.emit('error', 'Continuity reply checkpoint could not be saved: ' + str(exc))

    def continuity_explicit(self, text, kind=None):
        if not self._continuity_enabled():
            return None
        item = self.continuity.remember(text, self.continuity_session_id, kind)
        self._continuity_superseded_preferences()
        self._continuity_refresh()
        return item

    def continuity_prompt_context(self):
        if not self._continuity_enabled():
            return ''
        legacy = [x for x in getattr(self, 'memory', {}).get('preferences', [])
                  if x.get('status') in ('learned', 'pinned') and x.get('scope') in ('shared', self.director_voice_key())]
        legacy.sort(key=lambda x: (x.get('status') == 'pinned', float(x.get('confidence', 0))), reverse=True)
        return self.continuity.context(getattr(self, 'continuity_query', ''), self.continuity_session_id,
                                       exclude_texts=[x.get('text', '') for x in legacy[:16]],
                                       facts_only=bool(getattr(self, 'creative', None)))

    def continuity_rows(self):
        return self.continuity.rows() if getattr(self, 'continuity', None) is not None else []

    def continuity_forget(self, ident):
        if not getattr(self, 'continuity', None):
            return False
        # Also remove an explicit-memory duplicate in the legacy preference list,
        # so forgetting a fact cannot leave another prompt copy behind.
        row = next((x for x in self.continuity.rows() if x['id'] == ident), None)
        if not row or not self.continuity.forget(ident):
            return False
        with self.memory_lock:
            self.memory['preferences'] = [x for x in self.memory.get('preferences', [])
                                          if clean(x.get('text')).casefold() != row['text'].casefold()]
            self._save_memory_and_refresh()
        self._continuity_refresh()
        return True

    def continuity_pin(self, ident):
        if getattr(self, 'continuity', None) and self.continuity.pin(ident):
            self._continuity_refresh()
            return True
        return False

    def continuity_resolve(self, ident):
        if getattr(self, 'continuity', None) and self.continuity.resolve(ident):
            self._continuity_refresh()
            return True
        return False

    def set_rich_continuity(self, enabled):
        self.cfg['rich_continuity_enabled'] = bool(enabled)
        sys.modules[type(self).__module__].save_config(self.cfg)
        self._continuity_refresh()

    def _handle_continuity_command(self, text, timings):
        text = clean(text)
        explicit = re.search(r'^(?:please )?(?:remember|learn) (?:fact(?: that|:)?\s*|for next time[: ,]*\s*|this[: ,]+\s*|that )?(.{4,400})$', text, re.I)
        query = re.search(r'\bwhat do you remember (?:about|regarding) (.{2,160})', text, re.I)
        previous = bool(re.search(r'\b(?:where did we leave off|what did we (?:talk about|discuss|do) (?:last time|last session)|catch me up)\b', text, re.I))
        forget = re.match(r'^(?:please )?forget (?:that |about |the memory of )?(.{4,400})$', text, re.I)
        recall_all = bool(re.search(r'\b(?:what do you remember|what have you learned|show (?:me )?(?:your|the) memor(?:y|ies))\b', text, re.I))
        if not any((explicit, query, previous, forget, recall_all)):
            return False
        if not self._continuity_enabled():
            if explicit:
                self._emit_local_turn(text, 'Richer continuity is unavailable or paused; I haven’t saved that fact.', timings, 'MEMORY')
                return True
            return False  # Existing preference-memory commands remain available.
        try:
            if explicit:
                kind = 'open_thread' if re.search(r'remember for next time', text, re.I) else None
                if kind is None and not re.search(r'remember fact', text, re.I) and hasattr(self, 'remember_explicitly'):
                    item = self.remember_explicitly(explicit[1])
                else:
                    item = self.continuity_explicit(explicit[1], kind)
                reply = 'I’ll carry that into future conversations: ' + item['text']
            elif forget:
                wanted = clean(forget[1]).casefold().rstrip('.')
                rows = self.continuity_rows()
                matches = [x for x in rows if x['id'].casefold() == wanted or wanted == x['text'].casefold().rstrip('.')]
                if not matches:
                    matches = [x for x in rows if wanted in x['text'].casefold()]
                if len(matches) == 1:
                    self.continuity_forget(matches[0]['id'])
                    reply = 'I’ve removed that continuity memory and its saved conversation excerpts.'
                else:
                    reply = 'I couldn’t identify one exact continuity memory. Select the entry on the Memory tab and use Forget selected.'
            elif previous:
                episodes = [x for x in self.continuity_rows() if x['kind'] == 'session' and x['id'] != self.continuity_session_id]
                episodes.sort(key=lambda x: x['updated'], reverse=True)
                reply = ('Our previous ' + episodes[0]['mode'].replace('_', ' ') + ' conversation included: ' + episodes[0]['text'].removeprefix('Discussed: ')
                         if episodes else 'I don’t have a previous conversation checkpoint yet. This conversation will be available after a restart.')
            else:
                search = query[1] if query else ''
                recalled = self.continuity.recall(search, self.continuity_session_id, limit=4)
                if search:
                    recalled = [x for x in recalled if terms(search) & terms(x['text'])]
                legacy = [x['text'] for x in self.memory.get('preferences', []) if x.get('status') in ('learned', 'pinned')
                          and x.get('scope') in ('shared', self.director_voice_key())
                          and (not search or terms(search) & terms(x['text']))]
                memories = list(dict.fromkeys([x['text'] for x in recalled] + legacy))[:5]
                reply = ('From saved conversations and preferences: ' + '; '.join(clean(x, 240) for x in memories)
                         if memories else 'I don’t have a saved memory of that yet.' if search else 'I have no durable facts or earlier conversation notes yet.')
            self._emit_local_turn(text, reply[:1250], timings, 'MEMORY')
            return True
        except Exception as exc:
            self._emit_local_turn(text, 'I couldn’t complete that memory change: ' + str(exc), timings, 'MEMORY')
            return True
