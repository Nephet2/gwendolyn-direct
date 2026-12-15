"""Read Civet telemetry from the active application without owning Bluetooth."""
import threading
import time


def find_pressure_control(value):
    if isinstance(value, dict):
        if isinstance(value.get('pressure_control'), dict):
            return value['pressure_control']
        for child in value.values():
            found = find_pressure_control(child)
            if found is not None:
                return found
    return None


class CivetSensorBridge:
    def __init__(self, fetch):
        self.fetch = fetch
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.state = {}
        self.received = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stopped.is_set():
            try:
                control = find_pressure_control(self.fetch())
                if control is None:
                    raise ValueError('No Civet telemetry from the active app')
                state = dict(control.get('sensor') or {})
                state['pressure_control'] = {k: control.get(k) for k in
                    ('enabled', 'reduced', 'fault', 'volume_factor', 'settings')}
                with self.lock:
                    self.state, self.received = state, time.monotonic()
            except Exception:
                with self.lock:
                    self.state = {'fresh': False, 'connected': False,
                                  'status': 'Active app sensor telemetry unavailable'}
                    self.received = None
            self.stopped.wait(.5)

    def snapshot(self):
        with self.lock:
            state = dict(self.state)
            elapsed = time.monotonic() - self.received if self.received is not None else None
        age = state.get('age_seconds')
        age = (age or 0) + elapsed if elapsed is not None else None
        state.update(age_seconds=age, read_only=True)
        state['fresh'] = bool(state.get('fresh') and age is not None and age <= 1.5)
        if not state['fresh']:
            state['pressure_kpa'] = None
        return state

    def close(self):
        self.stopped.set()
