"""Offline "Hey Zenith" detector (Vosk). No audio leaves the PC while waiting."""
import json
import queue
import threading

from PySide6.QtCore import QObject, Signal

PHRASE = "hey z"


class WakeWordListener(QObject):
    detected = Signal()
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._model = None
        self._thread = None
        self._stop = threading.Event()

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self):
        if not self.running():
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        if self.running():
            self._thread.join(timeout=1)

    def _run(self, stop):
        try:
            import sounddevice as sd
            import vosk

            if self._model is None:  # first run downloads a small English model
                self._model = vosk.Model(lang="en-us")
            rec = vosk.KaldiRecognizer(self._model, 16000, json.dumps([PHRASE, "[unk]"]))
            audio = queue.Queue()
            heard = False
            with sd.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16", channels=1,
                                   callback=lambda data, *_: audio.put(bytes(data))):
                while not stop.is_set() and not heard:
                    try:
                        chunk = audio.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(chunk):
                        heard = PHRASE in json.loads(rec.Result()).get("text", "")
            if heard and not stop.is_set():  # emitted after the mic is released
                self.detected.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
