import time
import threading

_lock = threading.Lock()


class RunStats:
    """Counts Gemini calls, tokens and time for one run."""

    def __init__(self):
        self.t0 = time.time()
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    def add_call(self, tokens_in, tokens_out):
        with _lock:
            self.calls += 1
            self.tokens_in += tokens_in
            self.tokens_out += tokens_out

    def seconds(self):
        return round(time.time() - self.t0, 1)