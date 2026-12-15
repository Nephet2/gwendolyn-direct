"""Conversation fixes chosen in the Gwendolyn-Turn-AB study (deployed 2026-11-24).

Seven runtime patches, installed last by gwendolyn_entry.py (Vector mode only):
honest_failure, natural_approval, announce_reason, status_answer (conversation_patches.py)
and heard_history, heard_store, heard_recap (heard_tracking.py).

Rollback: restore gwendolyn_entry.py and video_profile.py from
backup-conversation-fixes-20261124; these three modules are then unused.
"""
PIPELINE = ['honest_failure', 'natural_approval', 'announce_reason', 'status_answer']


def install(gw, log=None):
    log = log or gw.log
    from conversation_patches import apply
    import heard_tracking
    applied = apply(gw, PIPELINE, log) + heard_tracking.install(gw, log)
    log('CONVERSATION FIXES installed: ' + ', '.join(applied))
    return applied
