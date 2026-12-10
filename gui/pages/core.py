from datetime import datetime
import math
import re
from typing import Dict, List
from urllib.parse import parse_qs, urlparse

from groq import Groq
from markdown_it import MarkdownIt
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTextBlockFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import AI_MODEL, GROQ_API_KEY
from core.audio_visualizer import AudioTelemetryFrame
from core.graph import zenith_graph
from core.router import is_private_request
from core.speech_formatter import format_spoken_response
from core.voice import VoiceEngine
from core.voice_commands import VOICE_COMMANDS_HELP_MD, match_voice_app_command
from gui.styles import ThemePalette, get_theme_palette
from memory_extractor import extract_memories, should_extract_memories
from memory_system.manager import MemoryManager
from tools.system_actions import get_system_status, open_web_url
from tools.workspace_tools import open_generated_file

_MD = MarkdownIt("commonmark", {"html": False, "breaks": True})


def build_video_embed_url(url: str, embed_url: str = "") -> str:
    """Resolve a playable video URL (normalizing YouTube links to /watch) for in-chat playback."""
    raw_embed = (embed_url or "").strip()
    if "<iframe" in raw_embed.lower():
        m = re.search(r'src=["\']([^"\']+)["\']', raw_embed, re.IGNORECASE)
        raw_embed = m.group(1).strip() if m else ""

    for candidate in (url, raw_embed):
        clean = (candidate or "").strip()
        if not clean:
            continue
        try:
            parsed = urlparse(clean)
        except ValueError:
            continue
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        host = parsed.netloc.lower()
        if "youtu.be" in host:
            vid_id = parsed.path.strip("/").split("/")[0]
            if vid_id:
                return f"https://www.youtube.com/watch?v={vid_id}"
        if "youtube.com" in host or "youtube-nocookie.com" in host:
            vid_id = ""
            if parsed.path == "/watch":
                vid_id = (parse_qs(parsed.query).get("v") or [""])[0]
            elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
                parts = [p for p in parsed.path.split("/") if p]
                if len(parts) >= 2:
                    vid_id = parts[1]
            if vid_id:
                return f"https://www.youtube.com/watch?v={vid_id}"

    for candidate in (url, raw_embed):
        clean = (candidate or "").strip()
        try:
            parsed = urlparse(clean)
            if parsed.scheme in {"http", "https"} and parsed.netloc:
                return clean
        except ValueError:
            continue
    return ""


_YT_FULLSCREEN_JS = """
(() => {
  if (!document.getElementById('zenith-yt-style')) {
    const style = document.createElement('style');
    style.id = 'zenith-yt-style';
    style.textContent = `
      html, body, ytd-app, #page-manager, ytd-watch-flexy {
        margin: 0 !important;
        padding: 0 !important;
        overflow: hidden !important;
        background: #090D14 !important;
      }
      #masthead-container, #secondary, #below, ytd-merch-shelf-renderer, tp-yt-app-drawer {
        display: none !important;
      }
      #movie_player, #player-container, #player {
        position: fixed !important;
        inset: 0 !important;
        left: 0 !important;
        top: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
        max-width: 100vw !important;
        max-height: 100vh !important;
        z-index: 99999 !important;
        background: #000 !important;
      }
      .html5-video-container {
        position: fixed !important;
        inset: 0 !important;
        left: 0 !important;
        top: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
      }
      video, .html5-main-video {
        position: fixed !important;
        inset: 0 !important;
        left: 0 !important;
        top: 0 !important;
        width: 100vw !important;
        height: 100vh !important;
        max-width: 100vw !important;
        max-height: 100vh !important;
        object-fit: contain !important;
        transform: none !important;
      }
      .ytp-chrome-bottom {
        left: 12px !important;
        width: calc(100vw - 24px) !important;
      }
    `;
    (document.head || document.documentElement).appendChild(style);
  }
  window.dispatchEvent(new Event('resize'));
  const v = document.querySelector('video');
  if (v && v.paused) { v.play().catch(() => {}); }
})();
"""


class InlineVideoPlayer(QFrame):
    """Collapsible inline video player embedded inside CorePage using lazy QWebEngineView."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("infoCard")
        self.setFixedHeight(260)
        self.setVisible(False)
        self._current_url = ""
        self._web_view = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_lbl = QLabel("▶ NOW PLAYING")
        self.title_lbl.setObjectName("cardDetail")
        self.title_lbl.setWordWrap(False)

        self.browser_btn = QPushButton("Open in Browser")
        self.browser_btn.setObjectName("secondaryButton")
        self.browser_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browser_btn.clicked.connect(self._open_external)

        self.close_btn = QPushButton("Close")
        self.close_btn.setObjectName("dangerButton")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.stop)

        header.addWidget(self.title_lbl, 1)
        header.addWidget(self.browser_btn)
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        self.player_host = QVBoxLayout()
        self.player_host.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.player_host, 1)

        self.fallback_lbl = QLabel("")
        self.fallback_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        self.fallback_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fallback_lbl.setVisible(False)
        layout.addWidget(self.fallback_lbl)

    def _ensure_web_view(self):
        if self._web_view is not None:
            return self._web_view
        from PySide6.QtWebEngineCore import QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        view = QWebEngineView(self)
        settings = view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        view.loadFinished.connect(self._on_page_loaded)
        self.player_host.addWidget(view, 1)
        self._web_view = view
        return view

    def _inject_youtube_player_css(self):
        if self._web_view is None or not self.isVisible():
            return
        try:
            if "youtube.com/watch" in self._web_view.url().toString().lower():
                self._web_view.page().runJavaScript(_YT_FULLSCREEN_JS)
        except Exception:
            pass

    def _on_page_loaded(self, ok: bool):
        if not ok:
            return
        self._inject_youtube_player_css()
        QTimer.singleShot(500, self._inject_youtube_player_css)

    def play(self, url: str, title: str = "Video", embed_url: str = ""):
        self._current_url = url or embed_url
        clean_title = " ".join((title or "Video").split())[:72]
        self.title_lbl.setText(f"▶ NOW PLAYING: {clean_title}")
        target = build_video_embed_url(url, embed_url)
        if not target:
            self.fallback_lbl.setText("Invalid video URL.")
            self.fallback_lbl.setVisible(True)
            self.setVisible(True)
            return

        try:
            view = self._ensure_web_view()
            self.fallback_lbl.setVisible(False)
            view.setVisible(True)
            view.setUrl(QUrl(target))
        except Exception as exc:
            self.fallback_lbl.setText(f"Inline player unavailable ({exc}). Click 'Open in Browser'.")
            self.fallback_lbl.setVisible(True)
        self.setVisible(True)

    def _open_external(self):
        if self._current_url:
            open_web_url(self._current_url)

    def stop(self):
        if self._web_view is not None:
            try:
                self._web_view.setUrl(QUrl("about:blank"))
            except Exception:
                pass
        self._current_url = ""
        self.setVisible(False)


class ChatWorker(QThread):
    response_ready = Signal(dict)
    error_occurred = Signal(str)

    def __init__(self, user_input: str, db_path=None, voice_mode: bool = False):
        super().__init__()
        self.user_input = user_input
        self.db_path = db_path
        self.voice_mode = voice_mode

    def run(self):
        try:
            memory = MemoryManager(db_path=self.db_path)
            memory.initialize()

            is_private = is_private_request(self.user_input)

            conversation = memory.get_chat_history(limit=12)
            conversation.append({"role": "user", "content": self.user_input})

            active_model = memory.get_setting("ai_model", AI_MODEL)
            result = zenith_graph.invoke({
                "messages": conversation,
                "memories": [],
                "user_input": self.user_input,
                "intent": "",
                "response": "",
                "model": active_model,
                "ui_mode": True,
                "voice_mode": self.voice_mode,
            })

            answer = result.get("response", "")
            artifacts = result.get("artifacts", [])
            intent = result.get("intent", "conversation")
            spoken_answer = format_spoken_response(
                answer,
                intent=intent,
                artifacts=artifacts,
                user_query=self.user_input,
            )
            if not is_private:
                memory.save_chat("user", self.user_input)
                stored_answer = (
                    "[Displayed saved memories]"
                    if intent == "memory"
                    else answer
                )
                memory.save_chat("assistant", stored_answer)

            auto_extract = memory.get_setting("auto_extract_memory", "1") == "1"
            should_extract = (
                not is_private
                and auto_extract
                and bool(GROQ_API_KEY)
                and intent in {"conversation", "agent_tools"}
                and should_extract_memories(self.user_input)
            )

            self.response_ready.emit({
                "response": answer,
                "spoken_response": spoken_answer,
                "artifacts": artifacts,
                "tool_calls_log": result.get("tool_calls_log", []),
                "intent": intent,
                "latency_ms": result.get("latency_ms", 0),
                "model": result.get("model", active_model),
                "desktop_used": bool(result.get("desktop_context")),
                "extract_input": self.user_input if should_extract else "",
            })
        except Exception as error:
            self.error_occurred.emit(str(error))


class MemoryExtractWorker(QThread):
    memories_proposed = Signal(list)

    def __init__(self, user_input: str, db_path=None):
        super().__init__()
        self.user_input = user_input
        self.db_path = db_path

    def run(self):
        try:
            memory = MemoryManager(db_path=self.db_path)
            memory.initialize()
            active_model = memory.get_setting("ai_model", AI_MODEL)
            client = Groq(api_key=GROQ_API_KEY)
            existing = memory.get_all()
            extracted = extract_memories(
                client,
                self.user_input,
                existing_memories=existing,
                model=active_model,
            )
            existing_keys = {
                (m["category"], m["information"].strip().lower())
                for m in existing
            }
            fresh = [
                item for item in extracted
                if (item["category"], item["information"].strip().lower()) not in existing_keys
            ]
            if fresh:
                self.memories_proposed.emit(fresh)
        except Exception:
            pass


class TranscribeWorker(QThread):
    text_ready = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, voice_engine: VoiceEngine, audio_samples=None):
        super().__init__()
        self.voice_engine = voice_engine
        self.audio_samples = audio_samples

    def run(self):
        try:
            if self.audio_samples is not None:
                text = self.voice_engine.transcribe_samples(self.audio_samples)
            else:
                text = self.voice_engine.stop_and_transcribe()
            self.text_ready.emit(text)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class ListeningIndicator(QWidget):
    """JARVIS-grade electric-cyan Arc-Reactor HUD with ignition sweep, radial FFT corona & live wave ring."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(118, 118)
        self._palette: ThemePalette = get_theme_palette()
        self._state = "ONLINE"
        self._level = 0.0
        self._phase = 0.0
        self._angle_cw = 0.0
        self._angle_ccw = 0.0
        self._ignition = 0.0
        self._bands: List[float] = [0.0] * 28
        self._waveform: List[float] = [0.0] * 64
        self._audio_active = False

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def set_theme(self, palette: ThemePalette):
        self._palette = palette
        self.update()

    def trigger_ignition(self):
        """Play Iron-Man arc-reactor lock-on shockwave and rotational startup sweep."""
        self._ignition = 1.0
        self.update()

    def set_state(self, state: str):
        mapped = "ONLINE" if state.upper() == "READY" else state.upper()
        self._state = mapped
        self.update()

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))

    def set_audio_frame(self, frame: AudioTelemetryFrame):
        self._audio_active = bool(frame.active)
        if frame.bands:
            self._bands = list(frame.bands)
        if frame.waveform:
            self._waveform = list(frame.waveform)
        if frame.active:
            self._level = max(self._level * 0.4, frame.rms)

    def _tick(self):
        spin_boost = self._ignition * 13.5
        if self._state == "THINKING":
            speed_cw, speed_ccw, phase_step = 4.6, -6.0, 0.18
        elif self._state == "LISTENING":
            speed_cw, speed_ccw, phase_step = 2.8 + self._level * 2.2, -(3.6 + self._level * 2.4), 0.22
        elif self._state == "SPEAKING":
            speed_cw, speed_ccw, phase_step = 2.4 + self._level * 2.4, -(2.8 + self._level * 2.8), 0.18
        else:
            speed_cw, speed_ccw, phase_step = 0.75 + self._level * 1.4, -0.50, 0.06

        self._angle_cw = (self._angle_cw + speed_cw + spin_boost) % 360.0
        self._angle_ccw = (self._angle_ccw + speed_ccw - spin_boost * 1.2) % 360.0
        self._phase = (self._phase + phase_step) % (2 * math.pi)
        self._level *= 0.85
        if self._ignition > 0.0:
            self._ignition = max(0.0, self._ignition - 0.030)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2
        cy = self.height() / 2
        bass = sum(self._bands[:5]) / 5.0 if self._bands else 0.0
        energy = max(self._level, bass, self._ignition * 0.65)
        pulse = math.sin(self._phase) * 1.4 + (energy * 7.5)

        p = self._palette
        if self._state == "LISTENING":
            accent = QColor(p.listening)
        elif self._state == "THINKING":
            accent = QColor(p.thinking)
        else:
            accent = QColor(p.accent)

        bright_col = QColor(p.accent_bright)
        accent_soft = QColor(accent.red(), accent.green(), accent.blue(), 110)

        glow_r = min(58.0, 52.0 + pulse * 0.7)
        glow = QRadialGradient(QPointF(cx, cy), glow_r)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(78 + energy * 95)))
        glow.setColorAt(0.6, QColor(accent.red(), accent.green(), accent.blue(), 24))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QRectF(cx - glow_r, cy - glow_r, glow_r * 2, glow_r * 2))

        # Expanding holographic shockwave ring during ignition lock-on
        if self._ignition > 0.0:
            prog = 1.0 - self._ignition
            shock_r = 18.0 + prog * 39.0
            shock_alpha = int(max(0.0, self._ignition) * 230)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(bright_col.red(), bright_col.green(), bright_col.blue(), shock_alpha), 2.4))
            painter.drawEllipse(QRectF(cx - shock_r, cy - shock_r, shock_r * 2, shock_r * 2))
            if prog > 0.18:
                ring2_r = 16.0 + (prog - 0.18) * 38.0
                painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), int(shock_alpha * 0.6)), 1.6))
                painter.drawEllipse(QRectF(cx - ring2_r, cy - ring2_r, ring2_r * 2, ring2_r * 2))

        # Radial FFT spectrum corona + sequential startup calibration sweep
        spoke_count = len(self._bands) or 28
        base_r = 45.5
        sweep_idx = ((1.0 - self._ignition) * spoke_count) if self._ignition > 0.0 else -10.0
        for i in range(spoke_count):
            ang = math.radians(i * (360.0 / spoke_count) + self._angle_cw * 0.25)
            band_val = self._bands[i] if i < len(self._bands) else 0.0
            idle_nudge = 0.06 + 0.05 * abs(math.sin(self._phase + i * 0.45)) if not self._audio_active else 0.0
            sweep_boost = 0.0
            if self._ignition > 0.0:
                delta = min(abs(i - sweep_idx), spoke_count - abs(i - sweep_idx))
                if delta < 3.8:
                    sweep_boost = (1.0 - delta / 3.8) * 0.92 * self._ignition
            amp = min(1.0, max(band_val, idle_nudge, sweep_boost))
            inner = base_r - 1.5
            outer = min(57.5, base_r + 2.0 + amp * 10.5)
            alpha = int(60 + amp * 195) if (self._audio_active or sweep_boost > 0.05 or i % 2 == 0) else 38
            col = bright_col if sweep_boost > 0.45 else QColor(accent.red(), accent.green(), accent.blue(), min(255, alpha))
            painter.setPen(QPen(col, 1.6 if (self._audio_active or sweep_boost > 0.1) else 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(
                QPointF(cx + math.cos(ang) * inner, cy + math.sin(ang) * inner),
                QPointF(cx + math.cos(ang) * outer, cy + math.sin(ang) * outer),
            )

        r_outer = 42.0 + pulse * 0.22
        rect_outer = QRectF(cx - r_outer, cy - r_outer, r_outer * 2, r_outer * 2)
        painter.setPen(QPen(accent_soft, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for offset in (0, 120, 240):
            painter.drawArc(rect_outer, int((self._angle_cw + offset) * 16), 72 * 16)

        r_mid = 34.5 + pulse * 0.18
        rect_mid = QRectF(cx - r_mid, cy - r_mid, r_mid * 2, r_mid * 2)
        painter.setPen(QPen(accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for offset in (25, 205):
            painter.drawArc(rect_mid, int((self._angle_ccw + offset) * 16), 110 * 16)

        orb_rad = math.radians(-self._angle_cw)
        ox = cx + math.cos(orb_rad) * r_outer
        oy = cy + math.sin(orb_rad) * r_outer
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bright_col))
        painter.drawEllipse(QRectF(ox - 2.5, oy - 2.5, 5.0, 5.0))

        # Circular live voice-wave contour inside core perimeter
        r_core = 24.0 + pulse * 0.14
        if self._audio_active and self._waveform:
            wave_path = QPainterPath()
            n_pts = len(self._waveform)
            for idx, sample in enumerate(self._waveform):
                theta = (idx / float(n_pts)) * 2.0 * math.pi
                wr = r_core + 2.5 + float(sample) * 5.2
                px = cx + math.cos(theta) * wr
                py = cy + math.sin(theta) * wr
                if idx == 0:
                    wave_path.moveTo(px, py)
                else:
                    wave_path.lineTo(px, py)
            wave_path.closeSubpath()
            painter.setPen(QPen(bright_col, 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(wave_path)

        core_fill = QColor(p.listening_core_fill) if self._state == "LISTENING" else QColor(p.core_fill)
        painter.setPen(QPen(accent, 1.8))
        painter.setBrush(QBrush(core_fill))
        painter.drawEllipse(QRectF(cx - r_core, cy - r_core, r_core * 2, r_core * 2))

        painter.setPen(QColor(p.text_primary))
        font = painter.font()
        font.setPixelSize(8)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(cx - 24, cy - 7, 48, 14),
            Qt.AlignmentFlag.AlignCenter,
            self._state,
        )
        painter.end()


class WaveformWidget(QWidget):
    """Real-time 3-mode JARVIS audio visualizer with holographic startup scanner sweep."""

    MODES = ("dual", "spectrum", "oscilloscope")
    MODE_LABELS = {
        "dual": "DUAL CORE",
        "spectrum": "SPECTRUM",
        "oscilloscope": "OSCILLOSCOPE",
    }

    def __init__(self):
        super().__init__()
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to cycle JARVIS audio visualization mode (Dual Core / Spectrum / Oscilloscope)")
        self._palette: ThemePalette = get_theme_palette()
        self._mode_idx = 0
        self._state = "ONLINE"
        self._source = "idle"
        self._audio_active = False
        self._bars = [0.14] * 28
        self._peaks = [0.14] * 28
        self._waveform = [0.0] * 64
        self._phase = 0.0
        self._ignition = 0.0
        self._active = False
        self._level = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def set_theme(self, palette: ThemePalette):
        self._palette = palette
        self.update()

    def trigger_ignition(self):
        """Trigger holographic laser scan and energy wave across visualizer bars."""
        self._ignition = 1.0
        self.update()

    @property
    def mode(self) -> str:
        return self.MODES[self._mode_idx]

    def set_mode(self, mode: str):
        clean = (mode or "").strip().lower()
        if clean in self.MODES:
            self._mode_idx = self.MODES.index(clean)
            self.update()

    def cycle_mode(self):
        self._mode_idx = (self._mode_idx + 1) % len(self.MODES)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.cycle_mode()
        super().mousePressEvent(event)

    def set_state(self, state: str):
        self._state = "ONLINE" if state.upper() == "READY" else state.upper()
        self.update()

    def set_active(self, active: bool):
        self._active = bool(active)

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))

    def set_audio_frame(self, frame: AudioTelemetryFrame):
        self._audio_active = bool(frame.active)
        self._source = frame.source or "idle"
        if frame.bands:
            self._bars = [max(0.04, min(1.0, float(v))) for v in frame.bands]
        if frame.peaks:
            self._peaks = [max(0.04, min(1.0, float(v))) for v in frame.peaks]
        if frame.waveform:
            self._waveform = [max(-1.0, min(1.0, float(v))) for v in frame.waveform]
        if frame.active:
            self._level = max(self._level * 0.4, frame.rms)

    def _tick(self):
        self._phase += 0.28 if (self._active or self._audio_active or self._ignition > 0.0) else 0.075
        if self._ignition > 0.0:
            self._ignition = max(0.0, self._ignition - 0.028)

        if not self._audio_active:
            center = (len(self._bars) - 1) / 2.0
            scan = 1.0 - self._ignition
            n_bars = max(1, len(self._bars))
            for i in range(n_bars):
                dist = 1.0 - (abs(i - center) / (center + 1.0)) * 0.45
                idle_wave = 0.12 + 0.11 * abs(math.sin(self._phase + i * 0.42))
                active_boost = (
                    (0.22 + self._level * 0.78) * abs(math.sin(self._phase * 1.35 + i * 0.55))
                    if self._active
                    else 0.0
                )
                sweep_boost = 0.0
                if self._ignition > 0.0:
                    pos = i / float(max(1, n_bars - 1))
                    sweep_boost = math.exp(-((pos - scan) ** 2) / 0.018) * 0.88 * self._ignition
                target = min(1.0, max(sweep_boost, (idle_wave + active_boost) * dist))
                self._bars[i] = self._bars[i] * 0.40 + target * 0.60
                self._peaks[i] = max(self._bars[i], self._peaks[i] - 0.02)

            w_len = len(self._waveform)
            for j in range(w_len):
                pos = j / float(max(1, w_len - 1))
                env = math.sin(pos * math.pi)
                amp = max(self._ignition * 0.72, (0.48 * self._level + 0.22) if self._active else 0.10)
                self._waveform[j] = env * amp * math.sin(self._phase * 1.6 + j * 0.35)
        self.update()

    def _palette_colors(self):
        p = self._palette
        if self._state == "LISTENING" or self._source == "mic":
            return QColor(p.danger_text), QColor(p.listening), QColor(p.danger_border)
        if self._state == "THINKING":
            return QColor(p.accent_bright), QColor(p.thinking), QColor(p.accent_secondary)
        return QColor(p.accent_bright), QColor(p.accent), QColor(p.accent_secondary)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        mid_y = h / 2.0
        max_h = h - 8.0
        p = self._palette
        c_top, c_mid, c_bot = self._palette_colors()

        # Horizon baseline
        painter.setPen(QPen(QColor(p.border), 1.0))
        painter.drawLine(QPointF(0, mid_y), QPointF(w, mid_y))

        mode = self.mode
        draw_bars = mode in {"dual", "spectrum"}
        draw_wave = mode in {"dual", "oscilloscope"}
        usable_w = max(80.0, w - 76.0)

        if draw_bars and self._bars:
            count = len(self._bars)
            step = usable_w / float(count)
            bar_w = max(2.5, min(6.0, step * 0.58))
            gap = max(1.5, step - bar_w)
            total_w = count * bar_w + (count - 1) * gap
            start_x = max(4.0, (usable_w - total_w) / 2.0)

            grad = QLinearGradient(0, 0, 0, h)
            alpha_bar = 145 if mode == "dual" else 235
            grad.setColorAt(0.0, QColor(c_top.red(), c_top.green(), c_top.blue(), alpha_bar))
            grad.setColorAt(0.5, QColor(c_mid.red(), c_mid.green(), c_mid.blue(), alpha_bar))
            grad.setColorAt(1.0, QColor(c_bot.red(), c_bot.green(), c_bot.blue(), alpha_bar))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            for idx, val in enumerate(self._bars):
                bh = max(3.0, val * max_h)
                x = start_x + idx * (bar_w + gap)
                y = mid_y - (bh / 2.0)
                painter.drawRoundedRect(QRectF(x, y, bar_w, bh), 1.8, 1.8)

                if mode == "spectrum" and idx < len(self._peaks):
                    pk = max(val, self._peaks[idx]) * (max_h * 0.5)
                    cap_col = QColor(p.text_primary) if self._audio_active else QColor(c_top.red(), c_top.green(), c_top.blue(), 160)
                    painter.fillRect(QRectF(x, mid_y - pk - 1.5, bar_w, 1.5), cap_col)
                    painter.fillRect(QRectF(x, mid_y + pk, bar_w, 1.5), cap_col)

        if draw_wave and len(self._waveform) >= 2:
            n = len(self._waveform)
            path = QPainterPath()
            for idx, sample in enumerate(self._waveform):
                px = 4.0 + (idx / float(n - 1)) * (usable_w - 8.0)
                py = mid_y - float(sample) * (max_h * 0.46)
                if idx == 0:
                    path.moveTo(px, py)
                else:
                    prev_x = 4.0 + ((idx - 1) / float(n - 1)) * (usable_w - 8.0)
                    prev_y = mid_y - float(self._waveform[idx - 1]) * (max_h * 0.46)
                    cx = (prev_x + px) * 0.5
                    path.quadTo(prev_x, prev_y, cx, (prev_y + py) * 0.5)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c_mid.red(), c_mid.green(), c_mid.blue(), 75), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
            painter.setPen(QPen(QColor(p.accent_bright) if (self._audio_active or self._ignition > 0.0) else c_top, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)

        # Holographic laser scanner beam during ignition
        if self._ignition > 0.0:
            scan_x = 4.0 + (1.0 - self._ignition) * max(40.0, usable_w - 8.0)
            beam_alpha = int(min(255, self._ignition * 240))
            painter.setPen(QPen(QColor(c_mid.red(), c_mid.green(), c_mid.blue(), int(beam_alpha * 0.45)), 8.0))
            painter.drawLine(QPointF(scan_x, 2.0), QPointF(scan_x, h - 2.0))
            painter.setPen(QPen(QColor(c_top.red(), c_top.green(), c_top.blue(), beam_alpha), 1.8))
            painter.drawLine(QPointF(scan_x, 2.0), QPointF(scan_x, h - 2.0))

        # Compact telemetry tag on right edge
        src_tag = "IGNITION" if self._ignition > 0.1 else (self._source.upper() if self._audio_active else self._state)
        mode_tag = self.MODE_LABELS[mode]
        painter.setPen(QColor(p.text_muted))
        font = painter.font()
        font.setPixelSize(8)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(w - 72.0, 2.0, 68.0, 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, mode_tag)
        painter.setPen(QColor(p.accent_bright) if self._ignition > 0.1 else (c_mid if self._audio_active else QColor(p.text_dim)))
        painter.drawText(QRectF(w - 72.0, h - 16.0, 68.0, 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, src_tag)
        painter.end()


class JarvisHologramStage(QFrame):
    """Full-stage Iron-Man J.A.R.V.I.S. holographic core activated when clicking MIC."""

    end_voice_requested = Signal()
    show_chat_requested = Signal()
    commands_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("hudHeaderCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(270)

        self._state = "ONLINE"
        self._palette: ThemePalette = get_theme_palette()
        self._source = "idle"
        self._status_text = "VOICE LINK INITIALIZING..."
        self._transcript_text = "Speak naturally — I am listening."
        self._audio_active = False
        self._level = 0.0
        self._bands: List[float] = [0.0] * 28
        self._waveform: List[float] = [0.0] * 64
        self._phase = 0.0
        self._ignition = 0.0
        self._spin = [0.0, 45.0, 120.0, 210.0]

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(22)

        # Bottom controls overlay bar inside hologram stage
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.caption_lbl = QLabel("")
        self.caption_lbl.setWordWrap(True)
        self.caption_lbl.setStyleSheet("color: #BAE6FD; font-size: 13px; background: transparent;")
        footer.addWidget(self.caption_lbl, 1)

        self.chat_toggle_btn = QPushButton("Show Chat")
        self.chat_toggle_btn.setObjectName("secondaryButton")
        self.chat_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat_toggle_btn.clicked.connect(self.show_chat_requested.emit)
        footer.addWidget(self.chat_toggle_btn)

        self.commands_btn = QPushButton("Commands")
        self.commands_btn.setObjectName("secondaryButton")
        self.commands_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.commands_btn.setToolTip("Show all voice-assisted commands")
        self.commands_btn.clicked.connect(self.commands_requested.emit)
        footer.addWidget(self.commands_btn)

        self.end_voice_btn = QPushButton("End Voice")
        self.end_voice_btn.setObjectName("dangerButton")
        self.end_voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.end_voice_btn.clicked.connect(self.end_voice_requested.emit)
        footer.addWidget(self.end_voice_btn)

        outer.addLayout(footer)

    def trigger_ignition(self):
        """Launch dramatic concentric J.A.R.V.I.S. core ignition & target-lock sequence."""
        self._ignition = 1.0
        self.update()

    def set_state(self, state: str, status_text: str = ""):
        self._state = "ONLINE" if state.upper() == "READY" else state.upper()
        if status_text:
            self._status_text = status_text.lstrip("● ").strip()
        self.update()

    def set_transcript(self, caption: str):
        self._transcript_text = caption
        self.caption_lbl.setText(caption)
        self.update()

    def set_audio_frame(self, frame: AudioTelemetryFrame):
        self._audio_active = bool(frame.active)
        self._source = frame.source or "idle"
        if frame.bands:
            self._bands = [max(0.0, min(1.0, float(v))) for v in frame.bands]
        if frame.waveform:
            self._waveform = [max(-1.0, min(1.0, float(v))) for v in frame.waveform]
        if frame.active:
            self._level = max(self._level * 0.4, frame.rms)

    def _tick(self):
        if not self.isVisible() and self._ignition <= 0.0:
            return
        ig_boost = self._ignition * 9.5
        if self._state == "THINKING":
            speeds = (3.4, -4.6, 2.5, -1.8)
            p_step = 0.14
        elif self._state == "SPEAKING":
            speeds = (1.9 + self._level * 2.2, -(2.4 + self._level * 2.8), 1.4, -1.1)
            p_step = 0.14
        elif self._state == "LISTENING":
            speeds = (1.6 + self._level * 2.0, -(2.1 + self._level * 2.4), 1.2, -0.9)
            p_step = 0.12
        else:
            speeds = (0.7, -0.9, 0.5, -0.4)
            p_step = 0.06

        for i in range(4):
            direction = 1.0 if speeds[i] >= 0 else -1.0
            self._spin[i] = (self._spin[i] + speeds[i] + direction * ig_boost) % 360.0
        self._phase = (self._phase + p_step) % (2.0 * math.pi)
        self._level *= 0.88
        if self._ignition > 0.0:
            self._ignition = max(0.0, self._ignition - 0.022)
        self.update()

    def set_theme(self, palette: ThemePalette):
        self._palette = palette
        self.caption_lbl.setStyleSheet(f"color: {palette.accent_bright}; font-size: 13px; background: transparent;")
        self.update()

    def _accent_colors(self):
        p = self._palette
        if self._state == "LISTENING" or self._source == "mic":
            return QColor(p.listening), QColor(p.danger_text)
        if self._state == "THINKING":
            return QColor(p.thinking), QColor(p.accent_bright)
        return QColor(p.accent), QColor(p.accent_bright)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        # Leave space at bottom for ribbon + caption controls
        cx = w * 0.5
        cy = max(110.0, (h - 68.0) * 0.48)
        scale_r = max(72.0, min(w * 0.22, (h - 90.0) * 0.42))

        accent, bright = self._accent_colors()
        bass = sum(self._bands[:5]) / 5.0 if self._bands else 0.0
        energy = max(self._level, bass, self._ignition * 0.7)
        prog = 1.0 - self._ignition

        # Deep radial hologram glow
        aura_r = scale_r * (1.55 + energy * 0.28)
        aura = QRadialGradient(QPointF(cx, cy), aura_r)
        aura.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(72 + energy * 95)))
        aura.setColorAt(0.45, QColor(accent.red(), accent.green(), accent.blue(), int(26 + energy * 40)))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(aura))
        painter.drawEllipse(QRectF(cx - aura_r, cy - aura_r, aura_r * 2.0, aura_r * 2.0))

        # Ignition dual shockwave + corner HUD target lock brackets
        if self._ignition > 0.0:
            s_r = scale_r * (0.25 + prog * 1.45)
            alpha_s = int(max(0.0, self._ignition) * 235)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(224, 242, 254, alpha_s), 2.8))
            painter.drawEllipse(QRectF(cx - s_r, cy - s_r, s_r * 2.0, s_r * 2.0))
            if prog > 0.18:
                s2_r = scale_r * (0.15 + (prog - 0.18) * 1.35)
                painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), int(alpha_s * 0.7)), 1.8))
                painter.drawEllipse(QRectF(cx - s2_r, cy - s2_r, s2_r * 2.0, s2_r * 2.0))

            # Converging target-lock brackets
            pad = 26.0 + (self._ignition * 46.0)
            blen = 18.0
            painter.setPen(QPen(QColor(bright.red(), bright.green(), bright.blue(), alpha_s), 2.0))
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                bx = cx + sx * (scale_r * 1.35 + pad)
                by = cy + sy * (scale_r * 1.05 + pad * 0.6)
                painter.drawLine(QPointF(bx, by), QPointF(bx - sx * blen, by))
                painter.drawLine(QPointF(bx, by), QPointF(bx, by - sy * blen))

        # Subtle HUD radar crosshair lines
        cross_col = QColor(accent.red(), accent.green(), accent.blue(), 26)
        painter.setPen(QPen(cross_col, 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(cx - scale_r * 1.5, cy), QPointF(cx + scale_r * 1.5, cy))
        painter.drawLine(QPointF(cx, cy - scale_r * 1.15), QPointF(cx, cy + scale_r * 1.15))

        # 56-spoke radial FFT energy corona
        spoke_count = 56
        ring_r = scale_r * 0.92
        sweep_idx = prog * spoke_count if self._ignition > 0.0 else -10.0
        for i in range(spoke_count):
            ang = math.radians(i * (360.0 / spoke_count) + self._spin[0] * 0.2)
            band_idx = (i * len(self._bands)) // spoke_count if self._bands else 0
            band_val = self._bands[band_idx] if band_idx < len(self._bands) else 0.0
            idle_w = 0.07 + 0.06 * abs(math.sin(self._phase + i * 0.35)) if not self._audio_active else 0.0
            sw_boost = 0.0
            if self._ignition > 0.0:
                d = min(abs(i - sweep_idx), spoke_count - abs(i - sweep_idx))
                if d < 5.0:
                    sw_boost = (1.0 - d / 5.0) * 0.95 * self._ignition
            amp = min(1.0, max(band_val, idle_w, sw_boost))
            inner = ring_r - 2.0
            outer = ring_r + 4.0 + amp * (scale_r * 0.44)
            col = QColor("#E0F2FE") if sw_boost > 0.4 else QColor(accent.red(), accent.green(), accent.blue(), int(70 + amp * 185))
            painter.setPen(QPen(col, 2.0 if (self._audio_active or sw_boost > 0.1) else 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(
                QPointF(cx + math.cos(ang) * inner, cy + math.sin(ang) * inner),
                QPointF(cx + math.cos(ang) * outer, cy + math.sin(ang) * outer),
            )

        # 3D-tilted spinning gyroscopic holographic orbital rings
        ring_specs = (
            (scale_r * 1.06, 0.46, self._spin[2], 1.5, 95),
            (scale_r * 1.02, 0.38, -self._spin[3] + 55.0, 1.3, 85),
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for rx, y_tilt, rot_deg, pen_w, alpha_r in ring_specs:
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(rot_deg)
            painter.scale(1.0, y_tilt)
            painter.setPen(QPen(QColor(bright.red(), bright.green(), bright.blue(), alpha_r), pen_w))
            painter.drawEllipse(QRectF(-rx, -rx, rx * 2.0, rx * 2.0))
            painter.restore()

        # Segmented planar J.A.R.V.I.S. outer + mid orbital arcs with glowing satellites
        r1 = scale_r * 0.86 + energy * 4.0
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 170), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        rect1 = QRectF(cx - r1, cy - r1, r1 * 2.0, r1 * 2.0)
        for off in (0, 120, 240):
            painter.drawArc(rect1, int((self._spin[0] + off) * 16), 78 * 16)

        r2 = scale_r * 0.68 + energy * 3.0
        painter.setPen(QPen(bright, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        rect2 = QRectF(cx - r2, cy - r2, r2 * 2.0, r2 * 2.0)
        for off in (30, 210):
            painter.drawArc(rect2, int((self._spin[1] + off) * 16), 115 * 16)

        # Orbiting node spheres on outer arc
        for node_deg in (self._spin[0], self._spin[0] + 180.0):
            rad = math.radians(-node_deg)
            nx = cx + math.cos(rad) * r1
            ny = cy + math.sin(rad) * r1
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#E0F2FE")))
            painter.drawEllipse(QRectF(nx - 3.2, ny - 3.2, 6.4, 6.4))

        # Inner neural plasma wave contour & core label
        core_r = scale_r * 0.44 + energy * 5.0
        if self._waveform:
            path = QPainterPath()
            n_pts = len(self._waveform)
            for idx, smp in enumerate(self._waveform):
                th = (idx / float(n_pts)) * 2.0 * math.pi
                amp_s = float(smp) if self._audio_active else 0.08 * math.sin(self._phase * 1.5 + idx * 0.4)
                wr = core_r + 4.0 + amp_s * (scale_r * 0.16)
                px = cx + math.cos(th) * wr
                py = cy + math.sin(th) * wr
                if idx == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            path.closeSubpath()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(bright.red(), bright.green(), bright.blue(), 190), 1.8))
            painter.drawPath(path)

        painter.setPen(QPen(accent, 2.0))
        p = self._palette
        core_bg = QColor(p.listening_core_fill) if self._state == "LISTENING" else QColor(p.core_fill)
        painter.setBrush(QBrush(core_bg))
        painter.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2.0, core_r * 2.0))

        painter.setPen(QColor(p.text_primary))
        f = painter.font()
        f.setPixelSize(max(11, int(core_r * 0.28)))
        f.setBold(True)
        painter.setFont(f)
        painter.drawText(QRectF(cx - core_r, cy - 12.0, core_r * 2.0, 24.0), Qt.AlignmentFlag.AlignCenter, self._state)

        # Wide bottom flowing dual-ribbon oscilloscope across stage
        rib_y = h - 76.0
        rib_w = max(120.0, w - 48.0)
        if len(self._waveform) >= 2 and rib_y > cy + core_r * 0.6:
            wpath = QPainterPath()
            nw = len(self._waveform)
            for idx, sample in enumerate(self._waveform):
                px = 24.0 + (idx / float(nw - 1)) * rib_w
                val = float(sample) if self._audio_active else (0.14 + self._ignition * 0.5) * math.sin(self._phase * 1.4 + idx * 0.3)
                py = rib_y - val * 20.0
                if idx == 0:
                    wpath.moveTo(px, py)
                else:
                    px0 = 24.0 + ((idx - 1) / float(nw - 1)) * rib_w
                    v0 = float(self._waveform[idx - 1]) if self._audio_active else (0.14 + self._ignition * 0.5) * math.sin(self._phase * 1.4 + (idx - 1) * 0.3)
                    py0 = rib_y - v0 * 20.0
                    wpath.quadTo(px0, py0, (px0 + px) * 0.5, (py0 + py) * 0.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 85), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(wpath)
            painter.setPen(QPen(bright, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(wpath)

        # Stage status header text at top of hologram deck
        f_top = painter.font()
        f_top.setPixelSize(11)
        f_top.setBold(True)
        painter.setFont(f_top)
        painter.setPen(bright)
        top_txt = "VOICE LINK IGNITION..." if self._ignition > 0.2 else self._status_text
        painter.drawText(QRectF(18.0, 12.0, w - 36.0, 20.0), Qt.AlignmentFlag.AlignCenter, top_txt)
        painter.end()


def _shorten(text: str, max_len: int = 46) -> str:
    clean = " ".join((text or "").split())
    return clean if len(clean) <= max_len else clean[: max_len - 1] + "…"


class AnimatedGifLabel(QLabel):
    """Plays animated GIF frames reliably inside Qt layouts via QTimer + QPixmap."""

    def __init__(self, gif_path: str, max_w: int = 160, max_h: int = 108, max_frames: int = 48):
        super().__init__()
        self._frames: List[tuple[QPixmap, int]] = []
        self._idx = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._next_frame)
        self._load_gif(gif_path, max_w, max_h, max_frames)

    def _load_gif(self, gif_path: str, max_w: int, max_h: int, max_frames: int):
        try:
            from PIL import Image, ImageSequence

            with Image.open(gif_path) as im:
                for frame in ImageSequence.Iterator(im):
                    delay = int(frame.info.get("duration") or 80)
                    delay = max(35, min(500, delay))
                    rgba = frame.convert("RGBA")
                    raw = rgba.tobytes("raw", "RGBA")
                    qimg = QImage(raw, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()
                    pix = QPixmap.fromImage(qimg).scaled(
                        max_w,
                        max_h,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self._frames.append((pix, delay))
                    if len(self._frames) >= max_frames:
                        break
        except Exception:
            self._frames.clear()

        if self._frames:
            first_pix, first_delay = self._frames[0]
            self.setFixedSize(first_pix.size())
            self.setPixmap(first_pix)
            if len(self._frames) > 1:
                self._timer.start(first_delay)

    def is_valid(self) -> bool:
        return bool(self._frames)

    def current_frame_index(self) -> int:
        return self._idx

    def _next_frame(self):
        if len(self._frames) <= 1:
            return
        self._idx = (self._idx + 1) % len(self._frames)
        pix, delay = self._frames[self._idx]
        self.setPixmap(pix)
        self._timer.setInterval(delay)

    def stop(self):
        self._timer.stop()


def _render_markdown_html(text: str, palette: ThemePalette | None = None) -> str:
    p = palette or get_theme_palette()
    rendered = _MD.render(text or "")
    # Style code blocks and inline code cleanly for QTextEdit
    rendered = rendered.replace(
        "<code>",
        f"<code style='background-color:{p.bg_elevated}; color:{p.accent_bright}; padding:1px 5px; border-radius:4px; font-family:Consolas, monospace;'>",
    )
    rendered = rendered.replace(
        "<pre>",
        f"<pre style='background-color:{p.bg_app}; color:{p.accent_bright}; padding:10px; border:1px solid {p.border}; border-radius:8px; font-family:Consolas, monospace;'>",
    )
    return rendered


class CorePage(QWidget):
    data_changed = Signal()
    mic_level_signal = Signal(float)
    tts_finished_signal = Signal()
    vad_speech_start_signal = Signal()
    vad_utterance_ready_signal = Signal(object)
    voice_action_requested = Signal(str, str)

    def __init__(self, memory: MemoryManager | None = None):
        super().__init__()
        self.memory = memory or MemoryManager()
        self.memory.initialize()
        self._palette: ThemePalette = get_theme_palette(self.memory.get_setting("ui_theme"))
        self.voice = VoiceEngine()
        self.pending_memories: List[Dict] = []
        self._voice_session_active = False
        self._last_latency_ms = 0
        self._last_tools: List[str] = []
        self._last_file_path: str | None = None
        self._active_movies: List[AnimatedGifLabel] = []
        self._quick_buttons: List[QPushButton] = []
        self._extract_workers: List[QThread] = []

        self.mic_level_signal.connect(self._on_mic_level)
        self.tts_finished_signal.connect(self._on_tts_finished)
        self.vad_speech_start_signal.connect(self._on_vad_speech_start)
        self.vad_utterance_ready_signal.connect(self._on_vad_utterance_ready)
        self.build_ui()
        self.apply_theme(self._palette.name)
        self._load_recent_chat()
        self.refresh_dashboard()

    def apply_theme(self, theme_name: str | None = None):
        self._palette = get_theme_palette(theme_name)
        self.indicator.set_theme(self._palette)
        self.waveform.set_theme(self._palette)
        self.jarvis_stage.set_theme(self._palette)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_hud_telemetry)
        self._clock_timer.start(10000)

        self._audio_timer = QTimer(self)
        self._audio_timer.timeout.connect(self._pump_audio_visualizer)
        self._audio_timer.start(33)

        QTimer.singleShot(80, self.trigger_startup_animation)

    def _greeting_text(self) -> str:
        hour = datetime.now().hour
        period = "MORNING" if hour < 12 else ("AFTERNOON" if hour < 18 else "EVENING")
        name = self.memory.get_setting("user_name", "COMMANDER").upper()
        return f"GOOD {period}, {name}"

    def make_card(self, heading: str, content: str, detail: str | None = None, with_next_btn: bool = False):
        card = QFrame()
        card.setObjectName("infoCard")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(6)

        header_row = QHBoxLayout()
        title = QLabel(heading)
        title.setObjectName("cardHeading")
        header_row.addWidget(title)
        header_row.addStretch()

        next_btn = None
        if with_next_btn:
            next_btn = QPushButton("Next Step")
            next_btn.setObjectName("secondaryButton")
            next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            header_row.addWidget(next_btn)

        layout.addLayout(header_row)

        main_label = QLabel(content)
        main_label.setObjectName("cardContent")
        main_label.setWordWrap(True)
        layout.addWidget(main_label)

        detail_label = None
        if detail is not None:
            detail_label = QLabel(detail)
            detail_label.setObjectName("cardDetail")
            detail_label.setWordWrap(True)
            layout.addWidget(detail_label)

        return card, main_label, detail_label, next_btn

    def build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # CENTRE COMMAND COCKPIT
        centre = QWidget()
        centre_layout = QVBoxLayout(centre)
        centre_layout.setContentsMargins(18, 14, 18, 14)
        centre_layout.setSpacing(10)

        # Compact Tactical HUD Header Card
        hud_card = QFrame()
        hud_card.setObjectName("hudHeaderCard")
        hud_layout = QHBoxLayout(hud_card)
        hud_layout.setContentsMargins(16, 12, 16, 12)
        hud_layout.setSpacing(16)

        self.indicator = ListeningIndicator()
        hud_layout.addWidget(self.indicator)

        hud_mid = QVBoxLayout()
        hud_mid.setSpacing(4)
        self.greeting_label = QLabel(self._greeting_text())
        self.greeting_label.setObjectName("greeting")
        self.status_sub = QLabel("● NEURAL CORE ONLINE  •  TOOL ENGINE READY")
        self.status_sub.setObjectName("hudSubtitle")
        self.waveform = WaveformWidget()
        hud_mid.addWidget(self.greeting_label)
        hud_mid.addWidget(self.status_sub)
        hud_mid.addWidget(self.waveform)
        hud_layout.addLayout(hud_mid, 1)

        hud_right = QVBoxLayout()
        hud_right.setSpacing(6)
        pills_row = QHBoxLayout()
        pills_row.setSpacing(6)
        self.mem_pill = QLabel("MEMORIES: 0")
        self.mem_pill.setObjectName("hudPill")
        self.ram_pill = QLabel("RAM: --")
        self.ram_pill.setObjectName("hudPill")
        self.clock_pill = QLabel(datetime.now().strftime("%H:%M"))
        self.clock_pill.setObjectName("hudAccentPill")
        pills_row.addWidget(self.mem_pill)
        pills_row.addWidget(self.ram_pill)
        pills_row.addWidget(self.clock_pill)

        actions_mini = QHBoxLayout()
        actions_mini.addStretch()
        self.clear_chat_btn = QPushButton("Clear Chat")
        self.clear_chat_btn.setObjectName("secondaryButton")
        self.clear_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_chat_btn.clicked.connect(self.clear_conversation)
        actions_mini.addWidget(self.clear_chat_btn)

        hud_right.addLayout(pills_row)
        hud_right.addLayout(actions_mini)
        hud_layout.addLayout(hud_right)

        centre_layout.addWidget(hud_card)

        # Main Center Viewport: Chat Feed <-> Full-Stage J.A.R.V.I.S. Hologram Assistant
        self.center_stack = QStackedWidget()
        self.response_area = QTextEdit()
        self.response_area.setObjectName("conversation")
        self.response_area.setReadOnly(True)
        self.response_area.setPlaceholderText(
            "Ask Z.E.N.I.T.H anything—build webpages, search local files, schedule reminders, or run routines..."
        )
        self.jarvis_stage = JarvisHologramStage()
        self.jarvis_stage.end_voice_requested.connect(self._end_voice_session)
        self.jarvis_stage.show_chat_requested.connect(self.show_chat_view)
        self.jarvis_stage.commands_requested.connect(self.show_voice_commands)

        self.center_stack.addWidget(self.response_area)
        self.center_stack.addWidget(self.jarvis_stage)
        centre_layout.addWidget(self.center_stack, 1)

        # Collapsible in-chat video player
        self.video_player = InlineVideoPlayer()
        centre_layout.addWidget(self.video_player)

        # Inline image artifacts strip
        self.artifacts_scroll = QScrollArea()
        self.artifacts_scroll.setFixedHeight(120)
        self.artifacts_scroll.setWidgetResizable(True)
        self.artifacts_scroll.setVisible(False)
        self.artifacts_container = QWidget()
        self.artifacts_layout = QHBoxLayout(self.artifacts_container)
        self.artifacts_layout.setContentsMargins(6, 4, 6, 4)
        self.artifacts_layout.setSpacing(10)
        self.artifacts_scroll.setWidget(self.artifacts_container)
        centre_layout.addWidget(self.artifacts_scroll)

        # File artifact quick-open bar
        self.file_banner = QFrame()
        self.file_banner.setObjectName("infoCard")
        self.file_banner.setVisible(False)
        fb_layout = QHBoxLayout(self.file_banner)
        fb_layout.setContentsMargins(14, 8, 14, 8)
        self.file_banner_lbl = QLabel("")
        self.file_banner_lbl.setWordWrap(True)
        open_gen_btn = QPushButton("Open Output")
        open_gen_btn.setObjectName("primaryButton")
        open_gen_btn.clicked.connect(self._open_last_file)
        fb_layout.addWidget(self.file_banner_lbl, 1)
        fb_layout.addWidget(open_gen_btn)
        centre_layout.addWidget(self.file_banner)

        # Pending extracted memories confirmation bar
        self.memory_prompt_bar = QFrame()
        self.memory_prompt_bar.setObjectName("infoCard")
        self.memory_prompt_bar.setVisible(False)
        mp_layout = QHBoxLayout(self.memory_prompt_bar)
        mp_layout.setContentsMargins(14, 8, 14, 8)
        self.memory_prompt_label = QLabel("")
        self.memory_prompt_label.setWordWrap(True)
        save_mem_btn = QPushButton("Save Memories")
        save_mem_btn.setObjectName("primaryButton")
        save_mem_btn.clicked.connect(self.save_proposed_memories)
        discard_mem_btn = QPushButton("Discard")
        discard_mem_btn.setObjectName("secondaryButton")
        discard_mem_btn.clicked.connect(self.discard_proposed_memories)
        mp_layout.addWidget(self.memory_prompt_label, 1)
        mp_layout.addWidget(save_mem_btn)
        mp_layout.addWidget(discard_mem_btn)
        centre_layout.addWidget(self.memory_prompt_bar)

        # Unified Command Dock
        dock = QFrame()
        dock.setObjectName("commandDock")
        command_row = QHBoxLayout(dock)
        command_row.setContentsMargins(10, 8, 10, 8)
        command_row.setSpacing(8)

        self.command_input = QLineEdit()
        self.command_input.setObjectName("dockInput")
        self.command_input.setPlaceholderText("Command Z.E.N.I.T.H (Ctrl+L to focus)...")
        self.command_input.setMinimumHeight(40)

        self.mic_button = QPushButton("MIC")
        self.mic_button.setObjectName("micButton")
        self.mic_button.setMinimumWidth(80)
        self.mic_button.setFixedHeight(40)
        self.mic_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_button.clicked.connect(self.toggle_microphone)

        self.run_button = QPushButton("Send")
        self.run_button.setObjectName("runButton")
        self.run_button.setMinimumWidth(84)
        self.run_button.setFixedHeight(40)
        self.run_button.setCursor(Qt.CursorShape.PointingHandCursor)

        self.run_button.clicked.connect(self.send_message)
        self.command_input.returnPressed.connect(self.send_message)

        command_row.addWidget(self.command_input, 1)
        command_row.addWidget(self.mic_button)
        command_row.addWidget(self.run_button)
        centre_layout.addWidget(dock)

        # Quick Action Chips
        quick_row = QHBoxLayout()
        quick_row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        quick_row.setSpacing(6)

        for label, cmd in [
            ("⚡ Study Mode", "Start study mode"),
            ("✦ Explain Copied", "Explain what I copied"),
            ("▤ Find Project Files", "Find my project files"),
            ("◷ Remind 10m", "Remind me in 10 min to take a break"),
            ("⚙ System Status", "Check system status"),
        ]:
            button = QPushButton(label)
            button.setObjectName("quickButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, c=cmd: self.send_command_text(c))
            quick_row.addWidget(button)
            self._quick_buttons.append(button)
        quick_row.addStretch()

        centre_layout.addLayout(quick_row)

        root.addWidget(centre, 1)

    def _append_chat_html(self, speaker: str, body: str, tools: list | None = None, is_error: bool = False):
        p = self._palette
        body_html = _render_markdown_html(body, palette=p)
        if is_error:
            block = (
                f"<div style='margin: 8px 0; padding: 10px 14px; background-color: {p.danger_bg}; "
                f"border-left: 3px solid {p.listening}; border-radius: 8px;'>"
                f"<div style='color:{p.danger_text}; font-weight:bold; font-size:11px; margin-bottom:4px;'>SYSTEM ERROR</div>"
                f"<div style='color:{p.danger_text};'>{body_html}</div></div>"
            )
        elif speaker == "YOU":
            block = (
                f"<div style='margin: 8px 0; padding: 10px 14px; background-color: {p.bg_elevated}; "
                f"border-left: 3px solid {p.text_dim}; border-radius: 8px;'>"
                f"<div style='color:{p.text_muted}; font-weight:bold; font-size:11px; letter-spacing:1px; margin-bottom:4px;'>YOU</div>"
                f"<div style='color:{p.text_primary};'>{body_html}</div></div>"
            )
        else:
            tool_badge = ""
            if tools:
                safe_tools = ", ".join(str(t) for t in tools)
                tool_badge = (
                    f" <span style='color:{p.badge_accent}; font-size:11px;'>"
                    f"[{safe_tools}]</span>"
                )
            block = (
                f"<div style='margin: 8px 0; padding: 10px 14px; background-color: {p.bg_card}; "
                f"border-left: 3px solid {p.accent}; border-radius: 8px;'>"
                f"<div style='color:{p.accent}; font-weight:bold; font-size:11px; letter-spacing:1px; margin-bottom:4px;'>"
                f"Z.E.N.I.T.H{tool_badge}</div>"
                f"<div style='color:{p.text_primary};'>{body_html}</div></div>"
            )
        cursor = self.response_area.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.response_area.document().isEmpty():
            cursor.insertBlock(QTextBlockFormat())
        else:
            cursor.setBlockFormat(QTextBlockFormat())
        cursor.insertHtml(block)
        self.response_area.setTextCursor(cursor)
        self.response_area.ensureCursorVisible()

    def _load_recent_chat(self):
        history = self.memory.get_chat_history(limit=6)
        for msg in history:
            role = "YOU" if msg.get("role") == "user" else "Z.E.N.I.T.H"
            self._append_chat_html(role, msg.get("content", ""))

    def _clear_chat_feed_only(self):
        for anim in self._active_movies:
            anim.stop()
        self._active_movies.clear()
        while self.artifacts_layout.count():
            item = self.artifacts_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._last_file_path = None
        self.video_player.stop()
        self.memory.clear_chat()
        self.memory.set_setting("last_turn_context", "")
        self.response_area.clear()
        self.file_banner.setVisible(False)
        self.artifacts_scroll.setVisible(False)

    def clear_conversation(self):
        self._end_voice_session()
        self._clear_chat_feed_only()

    def show_voice_commands(self):
        self._append_chat_html("Z.E.N.I.T.H", VOICE_COMMANDS_HELP_MD, tools=["voice_commands"])
        self.show_chat_view()

    def show_hologram_view(self):
        self.center_stack.setCurrentWidget(self.jarvis_stage)

    def show_chat_view(self):
        self.center_stack.setCurrentWidget(self.response_area)

    def trigger_startup_animation(self):
        self.indicator.trigger_ignition()
        self.waveform.trigger_ignition()
        if hasattr(self, "jarvis_stage"):
            self.jarvis_stage.trigger_ignition()

    def _set_hud_state(self, state: str, subtitle: str, active: bool):
        self.indicator.set_state(state)
        self.waveform.set_state(state)
        self.waveform.set_active(active)
        self.status_sub.setText(subtitle)
        if hasattr(self, "jarvis_stage"):
            self.jarvis_stage.set_state(state, subtitle)

    def _set_mic_button_active(self, active: bool, label: str = "END VOICE"):
        self.mic_button.setProperty("recording", active)
        self.mic_button.style().unpolish(self.mic_button)
        self.mic_button.style().polish(self.mic_button)
        self.mic_button.setText(label if active else "MIC")

    def _pump_audio_visualizer(self):
        frame = self.voice.analyzer.snapshot()
        self.indicator.set_audio_frame(frame)
        self.waveform.set_audio_frame(frame)
        if hasattr(self, "jarvis_stage"):
            self.jarvis_stage.set_audio_frame(frame)

    def _begin_handsfree_listen(self) -> bool:
        started = self.voice.start_recording(
            level_callback=lambda lvl: self.mic_level_signal.emit(lvl),
            on_speech_start=self.vad_speech_start_signal.emit,
            on_utterance_captured=lambda pcm: self.vad_utterance_ready_signal.emit(pcm),
        )
        if not started:
            return False
        self._set_mic_button_active(True, "END VOICE")
        self._set_hud_state("LISTENING", "● VOICE LINK ENGAGED — SPEAK NATURALLY", active=True)
        return True

    def _end_voice_session(self):
        self._voice_session_active = False
        self.voice.stop_handsfree_listening()
        self.voice.stop_speaking()
        self._set_mic_button_active(False)
        self.mic_button.setEnabled(True)
        self.show_chat_view()
        if getattr(self, "worker", None) is None or not self.worker.isRunning():
            self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)

    def _on_vad_speech_start(self):
        if self._voice_session_active:
            self._set_hud_state("LISTENING", "● HEARING VOICE INPUT...", active=True)

    def _on_vad_utterance_ready(self, audio_samples):
        if not self._voice_session_active:
            return
        self._set_hud_state("THINKING", "● TRANSCRIBING VOICE COMMAND...", active=True)
        self.transcribe_worker = TranscribeWorker(self.voice, audio_samples=audio_samples)
        self.transcribe_worker.text_ready.connect(self._on_transcription_ready)
        self.transcribe_worker.error_occurred.connect(self._on_transcription_error)
        self.transcribe_worker.start()

    def _on_tts_finished(self):
        if self.voice.is_recording():
            return
        if getattr(self, "worker", None) is not None and self.worker.isRunning():
            return
        if self._voice_session_active:
            if not self._begin_handsfree_listen():
                self._end_voice_session()
                self._append_chat_html("Z.E.N.I.T.H", "Microphone unavailable or no input device found.")
        else:
            self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)

    def _on_mic_level(self, level: float):
        self.indicator.set_level(level)
        self.waveform.set_level(level)

    def toggle_microphone(self):
        if not self._voice_session_active:
            self.voice.stop_speaking()
            self._voice_session_active = True
            self.jarvis_stage.set_transcript("Speak naturally — listening for your command.")
            self.show_hologram_view()
            self.trigger_startup_animation()
            self.voice.play_startup_chime()
            if not self._begin_handsfree_listen():
                self._voice_session_active = False
                self._set_mic_button_active(False)
                self.show_chat_view()
                self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)
                self._append_chat_html("Z.E.N.I.T.H", "Microphone unavailable or no input device found.")
        else:
            self._end_voice_session()

    def _speak_feedback(self, spoken_text: str):
        if not spoken_text:
            if self._voice_session_active:
                self._begin_handsfree_listen()
            return
        self.jarvis_stage.set_transcript(f"Z.E.N.I.T.H: {spoken_text}")
        if self._voice_session_active or self.memory.get_setting("tts_enabled", "0") == "1":
            self._set_hud_state("SPEAKING", "● SYNTHESIZING VOICE OUTPUT...", active=True)
            self.voice.speak_async(spoken_text, on_finished=self.tts_finished_signal.emit)

    def _handle_voice_ui_command(self, text: str) -> bool:
        """Execute unified app/UI voice or quick command across all tabs and controls."""
        cmd = match_voice_app_command(text)
        if cmd is None:
            return False

        act = cmd.action
        if act == "end_voice":
            self._end_voice_session()
            return True
        if act == "stop_speaking":
            self.voice.stop_speaking()
            self.jarvis_stage.set_transcript("Standing by.")
            if self._voice_session_active:
                self._begin_handsfree_listen()
            return True
        if act == "show_chat":
            self.show_chat_view()
        elif act == "show_hologram":
            self.show_hologram_view()
            self.trigger_startup_animation()
        elif act == "cycle_visualizer":
            self.waveform.cycle_mode()
        elif act == "clear_chat":
            self._clear_chat_feed_only()
        elif act == "close_video":
            self.video_player.stop()
        elif act == "open_video_browser":
            self.video_player._open_external()
        elif act == "open_output":
            self._open_last_file()
        elif act == "save_memories":
            if self.pending_memories:
                self.save_proposed_memories()
        elif act == "discard_memories":
            if self.pending_memories:
                self.discard_proposed_memories()
        elif act == "voice_help":
            self.show_voice_commands()
        elif act in {"navigate", "clear_completed_tasks", "clear_file_index", "enable_tts", "disable_tts", "set_theme"}:
            self.voice_action_requested.emit(act, cmd.payload)

        if cmd.spoken_reply:
            self._append_chat_html("Z.E.N.I.T.H", cmd.spoken_reply, tools=[f"voice:{act}"])
            self._speak_feedback(cmd.spoken_reply)
        elif self._voice_session_active:
            self._begin_handsfree_listen()
        return True

    def _on_transcription_ready(self, text: str):
        self.mic_button.setEnabled(True)
        clean = text.strip()
        if clean:
            self.jarvis_stage.set_transcript(f"YOU: {clean}")
            if self._handle_voice_ui_command(clean):
                return
            self.send_command_text(clean)
            return
        if self._voice_session_active:
            self._begin_handsfree_listen()
        else:
            self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)
            self._append_chat_html("Z.E.N.I.T.H", "Didn't catch any speech.")

    def _on_transcription_error(self, error: str):
        self.mic_button.setEnabled(True)
        self._append_chat_html("Z.E.N.I.T.H", error, is_error=True)
        if self._voice_session_active:
            self._begin_handsfree_listen()
        else:
            self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)

    def send_command_text(self, text: str):
        if getattr(self, "worker", None) is not None and self.worker.isRunning():
            return
        self.command_input.setText(text)
        self.send_message()

    def send_message(self):
        if getattr(self, "worker", None) is not None and self.worker.isRunning():
            return
        user_input = self.command_input.text().strip()
        if not user_input:
            return

        self.voice.stop_speaking()
        self.voice.stop_handsfree_listening()
        self._append_chat_html("YOU", user_input)
        self.command_input.clear()

        if self._handle_voice_ui_command(user_input):
            return

        self.run_button.setEnabled(False)
        self.command_input.setEnabled(False)
        for btn in self._quick_buttons:
            btn.setEnabled(False)
        self._set_hud_state("THINKING", "● PROCESSING WITH LANGGRAPH AGENT...", active=True)

        self.worker = ChatWorker(
            user_input,
            db_path=self.memory.db_path,
            voice_mode=self._voice_session_active,
        )
        self.worker.response_ready.connect(self.show_response)
        self.worker.error_occurred.connect(self.show_error)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    def show_response(self, payload: dict):
        answer = payload.get("response", "")
        artifacts = payload.get("artifacts", [])
        intent = payload.get("intent", "conversation")
        spoken = payload.get("spoken_response") or format_spoken_response(
            answer,
            intent=intent,
            artifacts=artifacts,
        )
        tools = [t.get("tool") for t in payload.get("tool_calls_log", []) if t.get("tool")]
        if payload.get("desktop_used") and "desktop_context" not in tools:
            tools = ["desktop_context", *tools]
        self._last_latency_ms = payload.get("latency_ms", 0)
        self._last_tools = tools

        self._append_chat_html("Z.E.N.I.T.H", answer, tools=tools)
        self._render_artifacts(artifacts)
        if hasattr(self, "jarvis_stage") and self._voice_session_active:
            self.jarvis_stage.set_transcript(f"Z.E.N.I.T.H: {_shorten(spoken, 130)}")

        should_speak = self._voice_session_active or (self.memory.get_setting("tts_enabled", "0") == "1")
        if should_speak:
            self._set_hud_state("SPEAKING", "● SYNTHESIZING VOICE OUTPUT...", active=True)
            self.voice.speak_async(spoken, on_finished=self.tts_finished_signal.emit)

        extract_input = payload.get("extract_input", "")
        if extract_input:
            mem_worker = MemoryExtractWorker(extract_input, db_path=self.memory.db_path)
            mem_worker.memories_proposed.connect(self.show_proposed_memories)
            mem_worker.finished.connect(lambda w=mem_worker: self._cleanup_extract_worker(w))
            self._extract_workers.append(mem_worker)
            mem_worker.start()

        self.refresh_dashboard()
        self.data_changed.emit()

    def _cleanup_extract_worker(self, worker: QThread):
        if worker in self._extract_workers:
            self._extract_workers.remove(worker)
        worker.deleteLater()

    def play_video_in_chat(self, art: dict):
        self.video_player.play(
            url=art.get("url", ""),
            title=art.get("title", "Video"),
            embed_url=art.get("embed_url", ""),
        )

    def _render_artifacts(self, artifacts: list):
        play_items = [a for a in artifacts if a.get("type") == "video_play" and a.get("url")]
        image_items = [a for a in artifacts if a.get("type") == "image" and a.get("path")]
        video_items = [a for a in artifacts if a.get("type") == "video" and a.get("url")]

        if play_items:
            self.play_video_in_chat(play_items[0])

        # Keep existing video thumbnail cards visible when user types "play 1"
        if play_items and not image_items and not video_items:
            return

        for anim in self._active_movies:
            anim.stop()
        self._active_movies.clear()

        while self.artifacts_layout.count():
            item = self.artifacts_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if image_items or video_items:
            for art in image_items:
                path = art["path"]
                is_gif = bool(art.get("is_gif")) or str(path).lower().endswith(".gif")
                if is_gif:
                    anim_lbl = AnimatedGifLabel(path)
                    if anim_lbl.is_valid():
                        anim_lbl.setObjectName("artifactMedia")
                        anim_lbl.setToolTip(art.get("title") or path)
                        self._active_movies.append(anim_lbl)
                        self.artifacts_layout.addWidget(anim_lbl)
                        continue

                pix = QPixmap(path)
                if not pix.isNull():
                    lbl = QLabel()
                    lbl.setObjectName("artifactMedia")
                    lbl.setPixmap(
                        pix.scaled(
                            160,
                            108,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                    lbl.setToolTip(art.get("title") or path)
                    self.artifacts_layout.addWidget(lbl)

            for art in video_items:
                btn = QPushButton()
                btn.setObjectName("videoThumbButton")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                dur = f" ({art['duration']})" if art.get("duration") else ""
                btn.setToolTip(f"▶ Play in chat: {art.get('title', 'Video')}{dur}\n{art['url']}")
                if art.get("path"):
                    pix = QPixmap(art["path"])
                    if not pix.isNull():
                        btn.setIcon(QIcon(pix))
                        btn.setIconSize(QSize(148, 96))
                        btn.setFixedSize(164, 108)
                else:
                    btn.setText(f"▶ {art.get('title', 'Video')[:18]}{dur}")
                btn.clicked.connect(lambda _c=False, item_art=dict(art): self.play_video_in_chat(item_art))
                self.artifacts_layout.addWidget(btn)

            self.artifacts_layout.addStretch()
            self.artifacts_scroll.setVisible(True)
        else:
            self.artifacts_scroll.setVisible(False)

        file_items = [a for a in artifacts if a.get("type") == "file" and a.get("path")]
        if file_items:
            chosen = next(
                (a for a in file_items if a["path"].lower().endswith((".html", ".htm"))),
                file_items[0],
            )
            self._last_file_path = chosen["path"]
            self.file_banner_lbl.setText(f"Generated output ready: {chosen['path']}")
            self.file_banner.setVisible(True)

    def _open_last_file(self):
        if self._last_file_path:
            open_generated_file(self._last_file_path)

    def show_proposed_memories(self, items: list):
        self.pending_memories = items
        preview = "; ".join(f"[{m['category']}] {m['information']}" for m in items[:2])
        if len(items) > 2:
            preview += f" (+{len(items) - 2} more)"
        self.memory_prompt_label.setText(f"Remember {len(items)} item(s)? {preview}")
        self.memory_prompt_bar.setVisible(True)

    def save_proposed_memories(self):
        for item in self.pending_memories:
            replaces_id = item.get("replaces_id")
            if replaces_id:
                self.memory.supersede(
                    replaces_id,
                    item["category"],
                    item["information"],
                    importance=item.get("importance", 3),
                )
            else:
                self.memory.save(
                    item["category"],
                    item["information"],
                    importance=item.get("importance", 3),
                )
        self.pending_memories.clear()
        self.memory_prompt_bar.setVisible(False)
        self.refresh_dashboard()
        self.data_changed.emit()

    def discard_proposed_memories(self):
        self.pending_memories.clear()
        self.memory_prompt_bar.setVisible(False)

    def show_error(self, error: str):
        self._append_chat_html("Z.E.N.I.T.H", error, is_error=True)

    def worker_finished(self):
        self.run_button.setEnabled(True)
        self.command_input.setEnabled(True)
        for btn in self._quick_buttons:
            btn.setEnabled(True)
        self.command_input.setFocus()
        if self.voice.is_speaking():
            self._set_hud_state("SPEAKING", "● SYNTHESIZING VOICE OUTPUT...", active=True)
        elif self._voice_session_active:
            if not self._begin_handsfree_listen():
                self._end_voice_session()
        else:
            self._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)

    def shutdown(self):
        self._voice_session_active = False
        self._clock_timer.stop()
        self._audio_timer.stop()
        self.indicator._timer.stop()
        self.waveform._timer.stop()
        self.jarvis_stage._timer.stop()
        for anim in self._active_movies:
            anim.stop()
        self._active_movies.clear()
        self.video_player.stop()
        self.voice.close()
        if getattr(self, "worker", None) is not None and self.worker.isRunning():
            self.worker.wait(1500)
        if getattr(self, "transcribe_worker", None) is not None and self.transcribe_worker.isRunning():
            self.transcribe_worker.wait(1500)
        for mw in list(self._extract_workers):
            if mw.isRunning():
                mw.wait(1500)

    def _update_hud_telemetry(self):
        self.clock_pill.setText(datetime.now().strftime("%H:%M"))
        mem_count = len(self.memory.get_all())
        self.mem_pill.setText(f"MEMORIES: {mem_count}")
        sys_info = get_system_status()
        ram_pct = sys_info.get("ram_used_percent")
        self.ram_pill.setText(f"RAM: {ram_pct}%" if ram_pct is not None else f"CORES: {sys_info.get('cpu_cores', 1)}")

    def refresh_dashboard(self):
        self.greeting_label.setText(self._greeting_text())
        self._update_hud_telemetry()
