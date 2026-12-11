"""Connects the wake word and screen reading to the Core page."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton

from core.screen_vision import ScreenWorker, capture
from core.wake_word import WakeWordListener


class Extras:
    def __init__(self, page, button_row):
        self.page = page
        self.listener = WakeWordListener()
        self.listener.detected.connect(self._woken)
        self.listener.failed.connect(self._failed)
        self.on = page.memory.get_setting("wake_word", "0") == "1"
        self.button = QPushButton()
        self.button.setObjectName("secondaryButton")
        self.button.clicked.connect(self._toggle)
        button_row.addWidget(self.button)
        self._label()
        self.timer = QTimer(page)
        self.timer.timeout.connect(self._supervise)
        self.timer.start(800)

    def _label(self):
        self.button.setText("Hey Zenith: On" if self.on else "Hey Zenith: Off")

    def _toggle(self):
        self.on = not self.on
        self.page.memory.set_setting("wake_word", "1" if self.on else "0")
        self._label()
        self._supervise()

    def _supervise(self):
        """Wait for the wake word only while nothing else is using the mic or speaking."""
        voice = self.page.voice
        busy = (self.page._voice_session_active or voice.is_recording()
                or voice.is_handsfree_active() or voice.is_speaking())
        if self.on and not busy:
            self.listener.start()
        else:
            self.listener.stop()

    def _woken(self):
        if self.on and not self.page._voice_session_active:
            window = self.page.window()
            window.showNormal()
            window.activateWindow()
            self.page.toggle_microphone()

    def _failed(self, error: str):
        print(f"[wake word] {error}")
        self.on = False
        self.button.setText("Hey Zenith: Error")

    def read_screen(self, question: str):
        window = self.page.window()
        was_max = window.isMaximized()
        self.page.video_player.stop()  # bring the chat back to show the answer
        self.page.image_viewer.close_media()
        window.showMinimized()  # so the screenshot shows what is behind Zenith

        def shoot():
            try:
                image = capture()
            except Exception as exc:
                image = None
                self._answer(f"Could not take a screenshot: {exc}", False)
            window.showMaximized() if was_max else window.showNormal()
            if image:
                self.page.worker = ScreenWorker(question, image)
                self.page.worker.done.connect(self._answer)
                self.page.worker.start()

        self.page._set_hud_state("THINKING", "● READING YOUR SCREEN...", active=True)
        QTimer.singleShot(700, shoot)

    def _answer(self, text: str, ok: bool):
        page = self.page
        page._append_chat_html("Z.E.N.I.T.H", text, is_error=not ok)
        page._set_hud_state("ONLINE", "● NEURAL CORE ONLINE  •  TOOL ENGINE READY", active=False)
        page._speak_feedback(text[:500])

    def shutdown(self):
        self.timer.stop()
        self.listener.stop()
