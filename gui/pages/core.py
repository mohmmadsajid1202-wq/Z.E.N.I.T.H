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
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import AI_MODEL, GROQ_API_KEY
from core.graph import zenith_graph
from core.router import is_private_request
from core.voice import VoiceEngine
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

    def __init__(self, user_input: str, db_path=None):
        super().__init__()
        self.user_input = user_input
        self.db_path = db_path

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
            })

            answer = result.get("response", "")
            intent = result.get("intent", "conversation")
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
                "artifacts": result.get("artifacts", []),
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

    def __init__(self, voice_engine: VoiceEngine):
        super().__init__()
        self.voice_engine = voice_engine

    def run(self):
        try:
            text = self.voice_engine.stop_and_transcribe()
            self.text_ready.emit(text)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class ListeningIndicator(QWidget):
    """Compact electric-cyan Arc-Reactor HUD with rotating arcs & telemetry ticks."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(118, 118)
        self._state = "ONLINE"
        self._level = 0.0
        self._phase = 0.0
        self._angle_cw = 0.0
        self._angle_ccw = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(35)

    def set_state(self, state: str):
        mapped = "ONLINE" if state.upper() == "READY" else state.upper()
        self._state = mapped
        self.update()

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self):
        if self._state == "THINKING":
            speed_cw, speed_ccw, phase_step = 4.6, -6.0, 0.18
        elif self._state == "LISTENING":
            speed_cw, speed_ccw, phase_step = 2.8, -3.6, 0.22
        elif self._state == "SPEAKING":
            speed_cw, speed_ccw, phase_step = 2.2, -2.6, 0.14
        else:
            speed_cw, speed_ccw, phase_step = 0.75, -0.50, 0.06

        self._angle_cw = (self._angle_cw + speed_cw) % 360.0
        self._angle_ccw = (self._angle_ccw + speed_ccw) % 360.0
        self._phase = (self._phase + phase_step) % (2 * math.pi)
        self._level *= 0.85
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2
        cy = self.height() / 2
        pulse = math.sin(self._phase) * 1.6 + (self._level * 6.0)

        if self._state == "LISTENING":
            accent = QColor("#F43F5E")
        elif self._state == "THINKING":
            accent = QColor("#A78BFA")
        else:
            accent = QColor("#38BDF8")

        accent_soft = QColor(accent.red(), accent.green(), accent.blue(), 95)

        glow_r = 56.0 + pulse * 0.5
        glow = QRadialGradient(QPointF(cx, cy), glow_r)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 80))
        glow.setColorAt(0.6, QColor(accent.red(), accent.green(), accent.blue(), 22))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QRectF(cx - glow_r, cy - glow_r, glow_r * 2, glow_r * 2))

        bezel_r = 52.0
        for i in range(24):
            ang = math.radians(i * 15.0)
            is_major = (i % 6 == 0)
            inner = bezel_r - (5.5 if is_major else 2.5)
            painter.setPen(QPen(accent if is_major else QColor("#334155"), 1.4 if is_major else 1.0))
            painter.drawLine(
                QPointF(cx + math.cos(ang) * inner, cy + math.sin(ang) * inner),
                QPointF(cx + math.cos(ang) * bezel_r, cy + math.sin(ang) * bezel_r),
            )

        r_outer = 44.0 + pulse * 0.25
        rect_outer = QRectF(cx - r_outer, cy - r_outer, r_outer * 2, r_outer * 2)
        painter.setPen(QPen(accent_soft, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for offset in (0, 120, 240):
            painter.drawArc(rect_outer, int((self._angle_cw + offset) * 16), 72 * 16)

        r_mid = 36.0 + pulse * 0.2
        rect_mid = QRectF(cx - r_mid, cy - r_mid, r_mid * 2, r_mid * 2)
        painter.setPen(QPen(accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for offset in (25, 205):
            painter.drawArc(rect_mid, int((self._angle_ccw + offset) * 16), 110 * 16)

        orb_rad = math.radians(-self._angle_cw)
        ox = cx + math.cos(orb_rad) * r_outer
        oy = cy + math.sin(orb_rad) * r_outer
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#E0F2FE")))
        painter.drawEllipse(QRectF(ox - 2.5, oy - 2.5, 5.0, 5.0))

        r_core = 24.0 + pulse * 0.15
        core_fill = QColor("#3F1220") if self._state == "LISTENING" else QColor("#0E1A2B")
        painter.setPen(QPen(accent, 1.8))
        painter.setBrush(QBrush(core_fill))
        painter.drawEllipse(QRectF(cx - r_core, cy - r_core, r_core * 2, r_core * 2))

        painter.setPen(QColor("#F8FAFC"))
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
    """Mirrored cyan-indigo spectrum equalizer."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(34)
        self._bars = [0.18] * 26
        self._phase = 0.0
        self._active = False
        self._level = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(45)

    def set_active(self, active: bool):
        self._active = active

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self):
        self._phase += 0.30 if self._active else 0.07
        center = (len(self._bars) - 1) / 2.0
        for i in range(len(self._bars)):
            dist = 1.0 - (abs(i - center) / (center + 1.0)) * 0.50
            idle_wave = 0.16 + 0.14 * abs(math.sin(self._phase + i * 0.42))
            active_boost = (
                (0.24 + self._level * 0.76) * abs(math.sin(self._phase * 1.35 + i * 0.55))
                if self._active
                else 0.0
            )
            self._bars[i] = min(1.0, (idle_wave + active_boost) * dist)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        count = len(self._bars)
        bar_w = 4
        gap = 4
        total_w = count * bar_w + (count - 1) * gap
        start_x = max(4.0, (self.width() - total_w) / 2.0)
        mid_y = self.height() / 2.0
        max_h = self.height() - 6

        painter.setPen(QPen(QColor("#1E2E46"), 1.0))
        painter.drawLine(QPointF(0, mid_y), QPointF(self.width(), mid_y))

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor("#7DD3FC"))
        grad.setColorAt(0.5, QColor("#38BDF8"))
        grad.setColorAt(1.0, QColor("#6366F1"))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        for idx, val in enumerate(self._bars):
            h = max(4.0, val * max_h)
            x = start_x + idx * (bar_w + gap)
            y = mid_y - (h / 2.0)
            painter.drawRoundedRect(QRectF(x, y, bar_w, h), 2.0, 2.0)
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


def _render_markdown_html(text: str) -> str:
    rendered = _MD.render(text or "")
    # Style code blocks and inline code cleanly for QTextEdit
    rendered = rendered.replace(
        "<code>",
        "<code style='background-color:#1E293B; color:#7DD3FC; padding:1px 5px; border-radius:4px; font-family:Consolas, monospace;'>",
    )
    rendered = rendered.replace(
        "<pre>",
        "<pre style='background-color:#090D14; color:#BAE6FD; padding:10px; border:1px solid #1E293B; border-radius:8px; font-family:Consolas, monospace;'>",
    )
    return rendered


class CorePage(QWidget):
    data_changed = Signal()
    mic_level_signal = Signal(float)

    def __init__(self, memory: MemoryManager | None = None):
        super().__init__()
        self.memory = memory or MemoryManager()
        self.memory.initialize()
        self.voice = VoiceEngine()
        self.pending_memories: List[Dict] = []
        self._last_latency_ms = 0
        self._last_tools: List[str] = []
        self._last_file_path: str | None = None
        self._active_movies: List[AnimatedGifLabel] = []
        self._quick_buttons: List[QPushButton] = []
        self._extract_workers: List[QThread] = []

        self.mic_level_signal.connect(self._on_mic_level)
        self.build_ui()
        self._load_recent_chat()
        self.refresh_dashboard()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_hud_telemetry)
        self._clock_timer.start(10000)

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
        centre_layout.setContentsMargins(24, 18, 24, 18)
        centre_layout.setSpacing(12)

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

        # Spacious Markdown-Rendered Conversation Feed
        self.response_area = QTextEdit()
        self.response_area.setObjectName("conversation")
        self.response_area.setReadOnly(True)
        self.response_area.setPlaceholderText(
            "Ask Z.E.N.I.T.H anything—build webpages, search local files, schedule reminders, or run routines..."
        )
        centre_layout.addWidget(self.response_area, 1)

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
        self.mic_button.setFixedSize(64, 42)
        self.mic_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_button.clicked.connect(self.toggle_microphone)

        self.run_button = QPushButton("Send")
        self.run_button.setObjectName("runButton")
        self.run_button.setFixedSize(88, 42)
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
        quick_row.setSpacing(8)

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
        body_html = _render_markdown_html(body)
        if is_error:
            block = (
                "<div style='margin: 8px 0; padding: 10px 14px; background-color: #2B1218; "
                "border-left: 3px solid #F43F5E; border-radius: 8px;'>"
                "<div style='color:#FB7185; font-weight:bold; font-size:11px; margin-bottom:4px;'>SYSTEM ERROR</div>"
                f"<div style='color:#FFE4E6;'>{body_html}</div></div>"
            )
        elif speaker == "YOU":
            block = (
                "<div style='margin: 8px 0; padding: 10px 14px; background-color: #162033; "
                "border-left: 3px solid #64748B; border-radius: 8px;'>"
                "<div style='color:#94A3B8; font-weight:bold; font-size:11px; letter-spacing:1px; margin-bottom:4px;'>YOU</div>"
                f"<div style='color:#F1F5F9;'>{body_html}</div></div>"
            )
        else:
            tool_badge = ""
            if tools:
                safe_tools = ", ".join(str(t) for t in tools)
                tool_badge = (
                    f" <span style='color:#A78BFA; font-size:11px;'>"
                    f"[{safe_tools}]</span>"
                )
            block = (
                "<div style='margin: 8px 0; padding: 10px 14px; background-color: #111A2B; "
                "border-left: 3px solid #38BDF8; border-radius: 8px;'>"
                "<div style='color:#38BDF8; font-weight:bold; font-size:11px; letter-spacing:1px; margin-bottom:4px;'>"
                f"Z.E.N.I.T.H{tool_badge}</div>"
                f"<div style='color:#E2E8F0;'>{body_html}</div></div>"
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

    def clear_conversation(self):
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

    def _on_mic_level(self, level: float):
        self.indicator.set_level(level)
        self.waveform.set_level(level)

    def toggle_microphone(self):
        if not self.voice.is_recording():
            started = self.voice.start_recording(
                level_callback=lambda lvl: self.mic_level_signal.emit(lvl)
            )
            if not started:
                self._append_chat_html("Z.E.N.I.T.H", "Microphone unavailable or no input device found.")
                return
            self.mic_button.setProperty("recording", True)
            self.mic_button.style().unpolish(self.mic_button)
            self.mic_button.style().polish(self.mic_button)
            self.mic_button.setText("STOP")
            self.indicator.set_state("LISTENING")
            self.status_sub.setText("● LISTENING FOR VOICE INPUT...")
            self.waveform.set_active(True)
        else:
            self.mic_button.setProperty("recording", False)
            self.mic_button.style().unpolish(self.mic_button)
            self.mic_button.style().polish(self.mic_button)
            self.mic_button.setText("MIC")
            self.mic_button.setEnabled(False)
            self.indicator.set_state("THINKING")
            self.status_sub.setText("● TRANSCRIBING AUDIO...")
            self.waveform.set_active(False)

            self.transcribe_worker = TranscribeWorker(self.voice)
            self.transcribe_worker.text_ready.connect(self._on_transcription_ready)
            self.transcribe_worker.error_occurred.connect(self._on_transcription_error)
            self.transcribe_worker.start()

    def _on_transcription_ready(self, text: str):
        self.mic_button.setEnabled(True)
        self.indicator.set_state("ONLINE")
        self.status_sub.setText("● NEURAL CORE ONLINE  •  TOOL ENGINE READY")
        if text.strip():
            self.send_command_text(text.strip())
        else:
            self._append_chat_html("Z.E.N.I.T.H", "Didn't catch any speech.")

    def _on_transcription_error(self, error: str):
        self.mic_button.setEnabled(True)
        self.indicator.set_state("ONLINE")
        self.status_sub.setText("● NEURAL CORE ONLINE  •  TOOL ENGINE READY")
        self._append_chat_html("Z.E.N.I.T.H", error, is_error=True)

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

        self._append_chat_html("YOU", user_input)
        self.command_input.clear()

        self.run_button.setEnabled(False)
        self.command_input.setEnabled(False)
        for btn in self._quick_buttons:
            btn.setEnabled(False)
        self.indicator.set_state("THINKING")
        self.status_sub.setText("● PROCESSING WITH LANGGRAPH AGENT...")
        self.waveform.set_active(True)

        self.worker = ChatWorker(user_input, db_path=self.memory.db_path)
        self.worker.response_ready.connect(self.show_response)
        self.worker.error_occurred.connect(self.show_error)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    def show_response(self, payload: dict):
        answer = payload.get("response", "")
        tools = [t.get("tool") for t in payload.get("tool_calls_log", []) if t.get("tool")]
        if payload.get("desktop_used") and "desktop_context" not in tools:
            tools = ["desktop_context", *tools]
        self._last_latency_ms = payload.get("latency_ms", 0)
        self._last_tools = tools

        self._append_chat_html("Z.E.N.I.T.H", answer, tools=tools)
        self._render_artifacts(payload.get("artifacts", []))

        if self.memory.get_setting("tts_enabled", "0") == "1":
            self.indicator.set_state("SPEAKING")
            self.voice.speak_async(answer)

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
                        anim_lbl.setToolTip(art.get("title") or path)
                        self._active_movies.append(anim_lbl)
                        self.artifacts_layout.addWidget(anim_lbl)
                        continue

                pix = QPixmap(path)
                if not pix.isNull():
                    lbl = QLabel()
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
                btn.setObjectName("secondaryButton")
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
        self.indicator.set_state("ONLINE")
        self.status_sub.setText("● NEURAL CORE ONLINE  •  TOOL ENGINE READY")
        self.waveform.set_active(False)

    def shutdown(self):
        self._clock_timer.stop()
        self.indicator._timer.stop()
        self.waveform._timer.stop()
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
