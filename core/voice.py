from io import BytesIO
import subprocess
import threading
import wave
from typing import Callable, Optional

import numpy as np
from groq import Groq

from config import GROQ_API_KEY, WHISPER_MODEL


class VoiceEngine:
    """Handles microphone capture, live RMS amplitude, Groq Whisper STT, and Windows TTS."""

    def __init__(self, sample_rate: int = 16000, client=None):
        self.sample_rate = sample_rate
        self.client = client
        self._recording = False
        self._frames = []
        self._stream = None
        self._tts_process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    def _get_client(self):
        if self.client is None:
            self.client = Groq(api_key=GROQ_API_KEY)
        return self.client

    def is_recording(self) -> bool:
        return self._recording

    def start_recording(self, level_callback: Optional[Callable[[float], None]] = None) -> bool:
        try:
            import sounddevice as sd
        except Exception:
            return False

        with self._lock:
            if self._recording:
                return True
            self._frames = []
            self._recording = True

            def _audio_callback(indata, frames, time_info, status):
                if not self._recording:
                    return
                chunk = indata.copy()
                self._frames.append(chunk)
                if level_callback is not None:
                    rms = float(np.sqrt(np.mean(np.square(chunk))))
                    normalized = min(1.0, rms * 12.0)
                    level_callback(normalized)

            try:
                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="float32",
                    callback=_audio_callback,
                )
                self._stream.start()
                return True
            except Exception:
                self._recording = False
                self._stream = None
                return False

    def stop_and_transcribe(self) -> str:
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            frames = list(self._frames)
            self._frames = []

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        if not frames:
            return ""

        audio = np.concatenate(frames, axis=0).flatten()
        if len(audio) < int(self.sample_rate * 0.2):
            return ""

        pcm = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
        wav_buffer = BytesIO()
        with wave.open(wav_buffer, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm.tobytes())
        wav_buffer.seek(0)
        wav_buffer.name = "voice_input.wav"

        client = self._get_client()
        transcription = client.audio.transcriptions.create(
            file=("voice_input.wav", wav_buffer.read()),
            model=WHISPER_MODEL,
            response_format="text",
        )
        return str(transcription).strip()

    def stop_speaking(self) -> None:
        if self._tts_process is not None and self._tts_process.poll() is None:
            try:
                self._tts_process.terminate()
            except Exception:
                pass
        self._tts_process = None

    def close(self) -> None:
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            self._frames = []
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self.stop_speaking()

    def speak_async(self, text: str) -> None:
        clean = " ".join((text or "").split())[:600]
        if not clean:
            return
        self.stop_speaking()
        escaped = clean.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Speak('{escaped}')"
        )
        try:
            self._tts_process = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        except Exception:
            self._tts_process = None
