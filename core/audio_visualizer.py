from dataclasses import dataclass, field
import threading
import time
from typing import Dict, List, Optional, Tuple

import numpy as np


@dataclass
class AudioTelemetryFrame:
    """Thread-safe snapshot of live audio spectrum bands and waveform samples."""

    rms: float = 0.0
    peak: float = 0.0
    bands: List[float] = field(default_factory=list)
    peaks: List[float] = field(default_factory=list)
    waveform: List[float] = field(default_factory=list)
    source: str = "idle"
    active: bool = False


class AudioAnalyzer:
    """Computes real-time logarithmic FFT spectrum bands, peak hold, and waveform samples."""

    def __init__(
        self,
        band_count: int = 28,
        waveform_points: int = 64,
        fft_size: int = 1024,
        default_sample_rate: int = 16000,
    ):
        self.band_count = max(8, int(band_count))
        self.waveform_points = max(16, int(waveform_points))
        self.fft_size = max(256, int(fft_size))
        self.default_sample_rate = max(8000, int(default_sample_rate))

        self._lock = threading.Lock()
        self._ring = np.zeros(self.fft_size, dtype=np.float32)
        self._window = np.hanning(self.fft_size).astype(np.float32)
        self._band_ranges_cache: Dict[int, List[Tuple[int, int]]] = {}

        self._bands = np.zeros(self.band_count, dtype=np.float32)
        self._peaks = np.zeros(self.band_count, dtype=np.float32)
        self._waveform = np.zeros(self.waveform_points, dtype=np.float32)
        self._rms = 0.0
        self._peak = 0.0
        self._source = "idle"
        self._last_push_ts = 0.0
        self._last_sample_rate = self.default_sample_rate

    def _get_band_ranges(self, sample_rate: int) -> List[Tuple[int, int]]:
        cached = self._band_ranges_cache.get(sample_rate)
        if cached is not None:
            return cached

        nyquist = sample_rate * 0.5
        low_hz = 75.0
        high_hz = min(7500.0, nyquist * 0.92)
        if high_hz <= low_hz:
            high_hz = nyquist

        edges = np.geomspace(low_hz, high_hz, num=self.band_count + 1)
        freq_per_bin = float(sample_rate) / float(self.fft_size)
        max_bin = (self.fft_size // 2) - 1

        ranges: List[Tuple[int, int]] = []
        for idx in range(self.band_count):
            b0 = max(1, min(max_bin, int(edges[idx] / freq_per_bin)))
            b1 = max(b0 + 1, min(max_bin + 1, int(np.ceil(edges[idx + 1] / freq_per_bin))))
            ranges.append((b0, b1))

        self._band_ranges_cache[sample_rate] = ranges
        return ranges

    def push_samples(
        self,
        samples,
        sample_rate: Optional[int] = None,
        source: str = "mic",
    ) -> float:
        """Ingest mono/stereo PCM float samples and update FFT + waveform state. Returns normalized RMS."""
        arr = np.asarray(samples, dtype=np.float32)
        if arr.size == 0:
            return 0.0
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        else:
            arr = arr.reshape(-1)

        # Normalize int16-scale floats if caller passed integer samples
        max_abs = float(np.max(np.abs(arr))) if arr.size else 0.0
        if max_abs > 1.5:
            arr = np.clip(arr / 32768.0, -1.0, 1.0)

        sr = int(sample_rate or self.default_sample_rate)
        sr = max(8000, sr)

        raw_rms = float(np.sqrt(np.mean(np.square(arr)))) if arr.size else 0.0
        norm_rms = min(1.0, raw_rms * (8.5 if source == "tts" else 11.5))

        with self._lock:
            n = arr.size
            if n >= self.fft_size:
                self._ring[:] = arr[-self.fft_size :]
            else:
                self._ring = np.roll(self._ring, -n)
                self._ring[-n:] = arr

            # Windowed FFT magnitude
            windowed = self._ring * self._window
            spectrum = np.abs(np.fft.rfft(windowed)) / (self.fft_size * 0.25)

            ranges = self._get_band_ranges(sr)
            raw_bands = np.empty(self.band_count, dtype=np.float32)
            for idx, (b0, b1) in enumerate(ranges):
                mag = float(np.mean(spectrum[b0:b1])) if b1 > b0 else float(spectrum[b0])
                # Slight perceptual high-frequency tilt compensation + log compression
                tilt = 1.0 + (idx / max(1, self.band_count - 1)) * 0.65
                scaled = np.log1p(mag * tilt * 22.0) / np.log1p(22.0)
                raw_bands[idx] = min(1.0, max(0.0, float(scaled)))

            # Fast attack, smooth decay
            up_mask = raw_bands >= self._bands
            self._bands[up_mask] = self._bands[up_mask] * 0.30 + raw_bands[up_mask] * 0.70
            self._bands[~up_mask] = self._bands[~up_mask] * 0.78 + raw_bands[~up_mask] * 0.22
            self._peaks = np.maximum(self._peaks, self._bands)

            # Recent normalized time-domain slice for oscilloscope
            wave_slice = self._ring[-min(self.fft_size, self.waveform_points * 4) :]
            if wave_slice.size >= self.waveform_points:
                step = wave_slice.size / float(self.waveform_points)
                indices = np.floor(np.arange(self.waveform_points) * step).astype(int)
                sampled = wave_slice[indices]
            else:
                sampled = np.pad(wave_slice, (0, self.waveform_points - wave_slice.size))

            peak_amp = float(np.max(np.abs(sampled))) if sampled.size else 0.0
            gain = min(5.5, 0.85 / peak_amp) if peak_amp > 0.015 else 1.0
            self._waveform = np.clip(sampled * gain, -1.0, 1.0)

            self._rms = max(norm_rms, self._rms * 0.45 + norm_rms * 0.55)
            self._peak = max(self._peak, norm_rms)
            self._source = source
            self._last_sample_rate = sr
            self._last_push_ts = time.monotonic()

        return norm_rms

    def clear(self) -> None:
        """Reset active stream source while keeping visual state clean."""
        with self._lock:
            self._ring.fill(0.0)
            self._bands.fill(0.0)
            self._peaks.fill(0.0)
            self._waveform.fill(0.0)
            self._rms = 0.0
            self._peak = 0.0
            self._source = "idle"
            self._last_push_ts = 0.0

    def snapshot(self, now: Optional[float] = None) -> AudioTelemetryFrame:
        """Return smoothed telemetry frame with natural decay when audio pauses."""
        ts = time.monotonic() if now is None else now
        with self._lock:
            stale = self._last_push_ts <= 0.0 or (ts - self._last_push_ts) > 0.22
            if stale:
                self._bands *= 0.82
                self._peaks = np.maximum(0.0, np.maximum(self._bands, self._peaks - 0.028))
                self._waveform *= 0.72
                self._rms *= 0.78
                self._peak = max(0.0, self._peak - 0.03)
                if float(np.max(self._bands)) < 0.015 and self._rms < 0.015:
                    self._bands.fill(0.0)
                    self._waveform.fill(0.0)
                    self._rms = 0.0
                    self._source = "idle"
                    active = False
                else:
                    active = True
            else:
                self._peaks = np.maximum(self._bands, self._peaks - 0.014)
                self._peak = max(self._rms, self._peak - 0.02)
                active = True

            return AudioTelemetryFrame(
                rms=float(self._rms),
                peak=float(self._peak),
                bands=self._bands.tolist(),
                peaks=self._peaks.tolist(),
                waveform=self._waveform.tolist(),
                source=self._source if active else "idle",
                active=active,
            )
