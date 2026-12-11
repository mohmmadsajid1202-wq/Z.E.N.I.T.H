"""British neural voice for Z.E.N.I.T.H (online, via edge-tts)."""
import os
import wave

VOICE = "en-GB-RyanNeural"   # also try en-GB-ThomasNeural
RATE = "-4%"                 # slightly slower: calm delivery
PITCH = "-4Hz"               # slightly deeper


def synthesize(text: str, wav_path: str) -> bool:
    """Write speech to wav_path. False means: use the Windows voice instead."""
    mp3_path = wav_path + ".mp3"
    try:
        import edge_tts
        import soundfile as sf

        edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).save_sync(mp3_path)
        samples, rate = sf.read(mp3_path, dtype="int16", always_2d=True)
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(samples.shape[1])
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(samples.tobytes())
        return True
    except Exception as exc:
        print(f"[voice] neural voice unavailable, using Windows voice: {exc}")
        return False
    finally:
        if os.path.exists(mp3_path):
            os.unlink(mp3_path)
