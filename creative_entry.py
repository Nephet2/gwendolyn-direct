"""Install creative dialogue hooks after the existing interactive voice guards."""
import os
os.environ['GWENDOLYN_SESSION_MODE']='vector'
import gwendolyn_direct as gw
from interactive_voice import install as install_voice,add_panel as voice_panel
from creative_continuity import install as install_creativity,add_panel as creative_panel

install_voice(gw)
install_creativity(gw)
from dialogue_policy import install as install_dialogue,add_panel as dialogue_panel
install_dialogue(gw)

from conversational_muse import install as install_muse, add_panel as muse_panel
install_muse(gw)

def main():
    if not gw.acquire_single_instance():
        raise RuntimeError('Another Vector Gwendolyn app is running. Close that app before starting this copy.')
    app=gw.App()
    voice_panel(app,gw.save_config)
    creative_panel(app,gw.save_config)
    muse_panel(app,gw.save_config)
    dialogue_panel(app,gw.save_config)
    from desk_creative_memory import attach
    attach(app)
    from timed_events import attach as attach_timed_events
    attach_timed_events(app, gw)
    app.run()

if __name__=='__main__':
    main()
