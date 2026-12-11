from collections import deque
from io import BytesIO
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import wave
from typing import Callable, Optional

import numpy as np
from groq import Groq

from config import GROQ_API_KEY, WHISPER_MODEL
from core.audio_visualizer import AudioAnalyzer
from core.jarvis_voice import synthesize


class VoiceEngine:
    """Handles microphone capture, hands-free VAD voice interaction, live FFT telemetry, Groq Whisper STT, and streamed TTS."""

    def __init__(self, sample_rate: int = 16000, client=None, analyzer: Optional[AudioAnalyzer] = None):
        self.sample_rate = sample_rate
        self.client = client
        self.analyzer = analyzer or AudioAnalyzer(default_sample_rate=sample_rate)
        self._recording = False
        self._handsfree_active = False
        self._frames = []
        self._stream = None
        self._vad_thread: Optional[threading.Thread] = None
        self._vad_stop_event = threading.Event()
        self._tts_process: Optional[subprocess.Popen] = None
        self._tts_thread: Optional[threading.Thread] = None
        self._tts_stop_event = threading.Event()
        self._tts_generation = 0
        self._speaking = False
        self._lock = threading.Lock()

    def _get_client(self):
        if self.client is None:
            self.client = Groq(api_key=GROQ_API_KEY)
        return self.client

    def is_recording(self) -> bool:
        return self._recording or self._handsfree_active

    def is_handsfree_active(self) -> bool:
        return self._handsfree_active

    def is_speaking(self) -> bool:
        return self._speaking

    def play_startup_chime(self) -> None:
        """Play a brief harmonic J.A.R.V.I.S. ignition chime asynchronously without blocking UI."""
        if os.getenv("ZENITH_TEST_MODE") == "1":
            return

        def _chime():
            try:
                import sounddevice as sd

                sr = 22050
                dur = 0.24
                t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
                env = np.sin(np.pi * (t / dur)) ** 0.7
                # Crisp ascending sci-fi triad sweep (C5 -> E5 -> G5/B5 shimmer)
                sweep = (
                    0.35 * np.sin(2.0 * np.pi * (523.25 + 260.0 * (t / dur)) * t)
                    + 0.22 * np.sin(2.0 * np.pi * 1046.5 * t)
                    + 0.12 * np.sin(2.0 * np.pi * 1567.98 * t)
                ) * env * 0.22
                self.analyzer.push_samples(sweep, sample_rate=sr, source="tts")
                sd.play(sweep, samplerate=sr, blocking=True)
            except Exception:
                pass

        threading.Thread(target=_chime, daemon=True).start()

    def transcribe_samples(self, audio: np.ndarray) -> str:
        """Encode 1D float32 PCM samples to WAV and transcribe via Groq Whisper."""
        flat = np.asarray(audio, dtype=np.float32).reshape(-1)
        if len(flat) < int(self.sample_rate * 0.2):
            return ""

        pcm = np.clip(flat * 32767.0, -32768, 32767).astype(np.int16)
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

    def start_handsfree_listening(
        self,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_utterance_captured: Optional[Callable[[np.ndarray], None]] = None,
        on_level: Optional[Callable[[float], None]] = None,
        silence_sec: float = 1.05,
        max_utterance_sec: float = 18.0,
    ) -> bool:
        """Listen continuously, auto-detect speech onset & pause, and emit captured utterance PCM."""
        self.stop_handsfree_listening()
        try:
            import sounddevice as sd
        except Exception:
            return False

        blocksize = 512  # ~32ms at 16kHz
        stop_ev = threading.Event()
        self._vad_stop_event = stop_ev
        self._handsfree_active = True

        preroll: deque[np.ndarray] = deque(maxlen=14)
        utterance_chunks: list[np.ndarray] = []
        state = {
            "started": False,
            "consecutive_voice": 0,
            "cal_blocks": 0,
            "noise_sum": 0.0,
            "noise_floor": 0.008,
            "start_ts": 0.0,
            "last_voice_ts": 0.0,
            "captured": None,
        }

        def _vad_callback(indata, frames, time_info, status):
            if stop_ev.is_set() or state["captured"] is not None:
                return
            chunk = indata.copy().reshape(-1)
            raw_rms = float(np.sqrt(np.mean(np.square(chunk)))) if chunk.size else 0.0
            norm_level = self.analyzer.push_samples(chunk, sample_rate=self.sample_rate, source="mic")
            if on_level is not None:
                on_level(norm_level)

            now = time.monotonic()
            # Brief adaptive ambient noise calibration
            if state["cal_blocks"] < 10 and not state["started"]:
                state["noise_sum"] += raw_rms
                state["cal_blocks"] += 1
                state["noise_floor"] = state["noise_sum"] / float(state["cal_blocks"])
                preroll.append(chunk)
                return

            speech_thresh = max(0.016, min(0.075, state["noise_floor"] * 2.6 + 0.008))

            if not state["started"]:
                preroll.append(chunk)
                if raw_rms >= speech_thresh:
                    state["consecutive_voice"] += 1
                    if state["consecutive_voice"] >= 2:
                        state["started"] = True
                        state["start_ts"] = now
                        state["last_voice_ts"] = now
                        utterance_chunks.extend(preroll)
                        preroll.clear()
                        if on_speech_start is not None:
                            on_speech_start()
                else:
                    state["consecutive_voice"] = 0
                    # Slowly adapt noise floor while silent
                    state["noise_floor"] = state["noise_floor"] * 0.96 + raw_rms * 0.04
            else:
                utterance_chunks.append(chunk)
                if raw_rms >= speech_thresh * 0.68:
                    state["last_voice_ts"] = now

                spoken_dur = now - state["start_ts"]
                silent_dur = now - state["last_voice_ts"]
                if (silent_dur >= silence_sec and spoken_dur >= 0.32) or spoken_dur >= max_utterance_sec:
                    state["captured"] = np.concatenate(utterance_chunks, axis=0)
                    stop_ev.set()

        try:
            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                blocksize=blocksize,
                callback=_vad_callback,
            )
            stream.start()
        except Exception:
            self._handsfree_active = False
            return False

        def _watcher():
            try:
                while not stop_ev.is_set():
                    stop_ev.wait(0.04)
            finally:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
                self._handsfree_active = False
                if not self._speaking and not self._recording:
                    self.analyzer.clear()

            captured = state["captured"]
            if captured is not None and on_utterance_captured is not None:
                on_utterance_captured(captured)

        self._vad_thread = threading.Thread(target=_watcher, daemon=True)
        self._vad_thread.start()
        return True

    def stop_handsfree_listening(self) -> None:
        self._vad_stop_event.set()
        self._handsfree_active = False
        thread = self._vad_thread
        self._vad_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        if not self._speaking and not self._recording:
            self.analyzer.clear()

    def start_recording(
        self,
        level_callback: Optional[Callable[[float], None]] = None,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_utterance_captured: Optional[Callable[[np.ndarray], None]] = None,
    ) -> bool:
        if on_utterance_captured is not None:
            return self.start_handsfree_listening(
                on_speech_start=on_speech_start,
                on_utterance_captured=on_utterance_captured,
                on_level=level_callback,
            )

        self.stop_handsfree_listening()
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
                normalized = self.analyzer.push_samples(
                    chunk,
                    sample_rate=self.sample_rate,
                    source="mic",
                )
                if level_callback is not None:
                    level_callback(normalized)

            try:
                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=512,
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

        if not self._speaking:
            self.analyzer.clear()

        if not frames:
            return ""

        audio = np.concatenate(frames, axis=0).flatten()
        return self.transcribe_samples(audio)

    def stop_speaking(self) -> None:
        self._tts_generation += 1
        self._tts_stop_event.set()
        self._speaking = False
        proc = self._tts_process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._tts_process = None
        if not self._recording and not self._handsfree_active:
            self.analyzer.clear()

    def close(self) -> None:
        self.stop_handsfree_listening()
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
        thread = self._tts_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def _read_wav_as_float32(self, wav_path: str) -> tuple[np.ndarray, int, int]:
        with wave.open(wav_path, "rb") as wf:
            nchannels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            raw = wf.readframes(wf.getnframes())

        if sampwidth == 2:
            data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sampwidth == 1:
            data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif sampwidth == 4:
            data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sampwidth}")

        if nchannels > 1:
            data = data.reshape(-1, nchannels)
        else:
            data = data.reshape(-1, 1)
        return data, framerate, nchannels

    def play_wav_stream(
        self,
        wav_path: str,
        source: str = "tts",
        stop_event: Optional[threading.Event] = None,
    ) -> bool:
        """Stream a WAV file through sounddevice while feeding live FFT/waveform chunks to AudioAnalyzer."""
        try:
            import sounddevice as sd
            samples, framerate, nchannels = self._read_wav_as_float32(wav_path)
        except Exception:
            return False

        if samples.size == 0:
            return True

        block_frames = max(256, int(framerate * 0.032))
        ev = stop_event or threading.Event()
        try:
            with sd.OutputStream(samplerate=framerate, channels=nchannels, dtype="float32") as stream:
                for start in range(0, len(samples), block_frames):
                    if ev.is_set():
                        break
                    block = samples[start : start + block_frames]
                    self.analyzer.push_samples(block, sample_rate=framerate, source=source)
                    stream.write(block)
            return True
        except Exception:
            return False

    def speak_async(self, text: str, on_finished: Optional[Callable[[], None]] = None) -> None:
        clean = " ".join((text or "").split())[:600]
        if not clean:
            if on_finished is not None:
                try:
                    on_finished()
                except Exception:
                    pass
            return

        self.stop_speaking()
        gen_id = self._tts_generation
        stop_event = threading.Event()
        self._tts_stop_event = stop_event
        self._speaking = True

        def _tts_worker():
            wav_path = None
            try:
                tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                wav_path = tmp.name
                tmp.close()

                escaped_text = clean.replace("'", "''")
                escaped_wav = wav_path.replace("'", "''")
                if not synthesize(clean, wav_path):
                    ps_script = (
                        "Add-Type -AssemblyName System.Speech; "
                        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.SetOutputToWaveFile('{escaped_wav}'); "
                        f"$s.Speak('{escaped_text}'); "
                        "$s.Dispose()"
                    )
                    proc = subprocess.Popen(
                        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        close_fds=True,
                    )
                    self._tts_process = proc

                    while proc.poll() is None:
                        if stop_event.is_set():
                            try:
                                proc.terminate()
                            except Exception:
                                pass
                            return
                        stop_event.wait(0.03)

                    if stop_event.is_set():
                        return

                if stop_event.is_set():
                    return

                played = False
                if Path(wav_path).exists() and Path(wav_path).stat().st_size > 44:
                    played = self.play_wav_stream(wav_path, source="tts", stop_event=stop_event)

                if not played and not stop_event.is_set():
                    # Direct speaker fallback when sounddevice output stream is unavailable
                    fallback_script = (
                        "Add-Type -AssemblyName System.Speech; "
                        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.Speak('{escaped_text}')"
                    )
                    fb_proc = subprocess.Popen(
                        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", fallback_script],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        close_fds=True,
                    )
                    self._tts_process = fb_proc
                    while fb_proc.poll() is None:
                        if stop_event.is_set():
                            try:
                                fb_proc.terminate()
                            except Exception:
                                pass
                            return
                        stop_event.wait(0.05)
            except Exception:
                pass
            finally:
                if wav_path:
                    try:
                        os.unlink(wav_path)
                    except OSError:
                        pass
                if self._tts_generation == gen_id:
                    self._tts_process = None
                    self._speaking = False
                    if not self._recording and not self._handsfree_active:
                        self.analyzer.clear()
                    if on_finished is not None and not stop_event.is_set():
                        try:
                            on_finished()
                        except Exception:
                            pass

        self._tts_thread = threading.Thread(target=_tts_worker, daemon=True)
        self._tts_thread.start()
