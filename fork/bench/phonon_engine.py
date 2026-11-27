"""Phonon's own engine (Phonon.app's `phonon engine`, JSONL over stdin and
stdout) as a benchmark system: its speech model on a WAV, and its correction
of a transcript with screen text, the text before the cursor, and the app that
picks the writing mode.

It runs with a sandboxed HOME so a benchmark never touches the owner's Phonon
dictionary, settings or history; only the downloaded models are shared.
"""
import json, os, queue, subprocess, threading, time

ENGINE = "/Applications/Phonon.app/Contents/Helpers/phonon"
REAL = os.path.expanduser("~/Library/Application Support/Phonon")
APPS = {  # one app per writing mode, by Phonon's own app categories
    "minimal": {"bundle_id": "com.apple.TextEdit", "name": "TextEdit"},
    "casual": {"bundle_id": "com.apple.MobileSMS", "name": "Messages"},
    "formal": {"bundle_id": "com.apple.mail", "name": "Mail"},
    "prompt": {"bundle_id": "com.openai.chat", "name": "ChatGPT"},
}


def sandbox(home, vocabulary, number_pass=False):
    """A HOME whose Phonon folder links the real models and holds this run's
    dictionary and neutral settings (no style, no history, field context on)."""
    data = os.path.join(home, "Library/Application Support/Phonon")
    os.makedirs(data, exist_ok=True)
    os.makedirs(os.path.join(home, ".cache"), exist_ok=True)
    for name in ("converted-models", "model-verified"):
        link = os.path.join(data, name)
        if not os.path.lexists(link):
            os.symlink(os.path.join(REAL, name), link)
    for name in ("huggingface", "uv"):
        link = os.path.join(home, ".cache", name)
        if not os.path.lexists(link):
            os.symlink(os.path.expanduser(f"~/.cache/{name}"), link)
    settings = json.load(open(os.path.join(REAL, "settings.json")))
    settings.update({"style_preferences": {}, "local_history": False, "edit_learning": False,
                     "textbox_context": True, "screen_context": True, "writing_style": "app",
                     "writing_modes_by_app": {}, "check_for_updates": False, "number_pass": number_pass})
    json.dump(settings, open(os.path.join(data, "settings.json"), "w"), indent=1)
    entries = []
    for term in vocabulary:
        word, sounds = (term["term"], term.get("sounds_like") or []) if isinstance(term, dict) else (term, [])
        entries.append({"phrase": word, "source": "phonon-manual", "spoken_forms": sounds, "starred": True, "usage_count": 0})
    json.dump({"entries": entries, "schema_version": 1, "updated_at_unix_ms": int(time.time() * 1000)},
              open(os.path.join(data, "dictionary.json"), "w"), indent=1)
    return data


class Phonon:
    def __init__(self, home, vocabulary=(), log=None, number_pass=False):
        self.number_pass = number_pass
        self.data = sandbox(home, list(vocabulary), number_pass)
        env = dict(os.environ, HOME=home)
        self.proc = subprocess.Popen([ENGINE, "engine"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=log or subprocess.DEVNULL, text=True, bufsize=1, env=env)
        self.events = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.wait_ready()
        self.n = 0

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                pass

    def send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def wait_ready(self, timeout=900):
        end = time.time() + timeout
        while time.time() < end:
            event = self.events.get(timeout=end - time.time())
            if event.get("type") == "ready":
                return
        raise TimeoutError("phonon engine never became ready")

    def _result(self, kind, rid, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            event = self.events.get(timeout=max(0.1, end - time.time()))
            if event.get("id") != rid:
                continue
            if event.get("type") == "error":
                raise RuntimeError(event.get("msg"))
            # A streamed dictation sends partial transcripts first; only the
            # final one is the dictation's text.
            if event.get("type") == "result" and event.get("kind") == kind and not event.get("partial"):
                return event
        raise TimeoutError(f"no {kind} result for {rid}")

    def set_vocabulary(self, vocabulary):
        sandbox(os.path.dirname(os.path.dirname(os.path.dirname(self.data))), list(vocabulary), self.number_pass)
        self.send({"cmd": "reload_dictionary"})
        time.sleep(0.3)

    def transcribe(self, wav):
        self.n += 1
        rid = f"t{self.n}"
        started = time.time()
        self.send({"cmd": "transcribe", "path": wav, "id": rid})
        event = self._result("asr", rid)
        return event.get("text", ""), (time.time() - started) * 1000

    def polish(self, text, mode="minimal", screen=None, before=None):
        self.n += 1
        rid = f"p{self.n}"
        command = {"cmd": "polish", "text": text, "id": rid, "context": screen or "", "app": APPS[mode]}
        if before is not None:
            command["textbox"] = {"before_text": before, "selected_text": "", "after_text": ""}
        started = time.time()
        self.send(command)
        event = self._result("polish", rid)
        return event.get("text", ""), (time.time() - started) * 1000

    def close(self):
        try:
            self.send({"cmd": "shutdown"})
            self.proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.proc.kill()
