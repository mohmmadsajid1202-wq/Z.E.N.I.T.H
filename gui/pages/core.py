from PySide6.QtGui import QPainter, QPen, QBrush, QColor
from PySide6.QtCore import QRectF
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QTextEdit
from PySide6.QtGui import QTextCursor

from core.graph import jarvis_graph
from memory_system.manager import MemoryManager

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTextEdit 

class ChatWorker(QThread):
    response_ready = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, user_input):
        super().__init__()
        self.user_input = user_input

    def run(self):
        try:
            memory = MemoryManager()
            memory.initialize()

            text = self.user_input.lower().strip()

            private_phrases = [
                "don't save this",
                "dont save this",
                "do not save this",
                "don't remember this",
                "dont remember this",
                "do not remember this"
            ]

            is_private = any(
                phrase in text for phrase in private_phrases
            )

            conversation = memory.get_chat_history(limit=12)

            conversation.append({
                "role": "user",
                "content": self.user_input
            })

            result = jarvis_graph.invoke({
                "messages": conversation,
                "memories": [],
                "user_input": self.user_input,
                "intent": "",
                "response": ""
            })

            answer = result["response"]

            if not is_private:
                memory.save_chat("user", self.user_input)
                memory.save_chat("assistant", answer)

            self.response_ready.emit(answer)

        except Exception as error:
            self.error_occurred.emit(str(error))

class ListeningIndicator(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(160)
        self.setMinimumWidth(160)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2
        cy = self.height() / 2

        orange = QColor("#CA9165")
        mauve = QColor("#81656B")
        muted = QColor("#8E7D63")

        # Outer dotted ring
        pen = QPen(muted, 1)
        pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(cx - 68, cy - 68, 136, 136))

        # Second ring
        painter.setPen(QPen(mauve, 1))
        painter.drawEllipse(QRectF(cx - 53, cy - 53, 106, 106))

        # Dashed inner ring
        pen = QPen(orange, 1.2)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawEllipse(QRectF(cx - 43, cy - 43, 86, 86))

        # Main circular ring
        painter.setPen(QPen(orange, 1.5))
        painter.drawEllipse(QRectF(cx - 31, cy - 31, 62, 62))

        # Centre
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#4A413C")))
        painter.drawEllipse(QRectF(cx - 17, cy - 17, 34, 34))

        # Listening text
        painter.setPen(QColor("#E3D6D0"))
        font = painter.font()
        font.setPixelSize(5)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(cx - 18, cy - 5, 36, 10),
            Qt.AlignmentFlag.AlignCenter,
            "LISTENING"
        )

        painter.end()


class CorePage(QWidget):
    def __init__(self):
        super().__init__()
        self.build_ui()

    def make_card(self, heading, content, detail=None):
        card = QFrame()
        card.setObjectName("infoCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 17, 20, 17)
        layout.setSpacing(10)

        title = QLabel(heading)
        title.setObjectName("cardHeading")
        layout.addWidget(title)

        main = QLabel(content)
        main.setObjectName("cardContent")
        layout.addWidget(main)

        if detail:
            extra = QLabel(detail)
            extra.setObjectName("cardDetail")
            layout.addWidget(extra)

        return card

    def build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # LEFT NAVIGATION
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(110)

        nav_layout = QVBoxLayout(sidebar)
        nav_layout.setContentsMargins(0, 20, 0, 0)
        nav_layout.setSpacing(8)

        self.nav_buttons = []

        for name in ["CORE", "TASKS", "ROUTINES", "MEMORY",
                     "FILES", "BRAIN"]:
            button = QPushButton(name)
            button.setObjectName("navButton")
            button.setFixedHeight(55)
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            if name == "CORE":
                button.setProperty("active", True)

            nav_layout.addWidget(button)
            self.nav_buttons.append(button)

        nav_layout.addStretch()

        # CENTRE COMMAND AREA
        centre = QWidget()
        centre_layout = QVBoxLayout(centre)
        centre_layout.setContentsMargins(35, 30, 35, 30)
        centre_layout.setSpacing(18)

        greeting = QLabel("GOOD EVENING, [NAME]")
        greeting.setObjectName("greeting")
        greeting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        centre_layout.addWidget(greeting)

        centre_layout.addStretch(1)

        # LISTENING INDICATOR
        self.listening = QLabel("◉")
        self.listening.setObjectName("listening")
        self.listening.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.listening.setMinimumHeight(150)
        centre_layout.addWidget(self.listening)

        waveform = QLabel("▂▅▇▅▃▆▇▅▂▅▇▅▃")
        waveform.setObjectName("waveform")
        waveform.setAlignment(Qt.AlignmentFlag.AlignCenter)
        centre_layout.addWidget(waveform)

        self.response_area = QTextEdit()
        self.response_area.setObjectName("conversation")
        self.response_area.setReadOnly(True)
        self.response_area.setPlaceholderText(
            "JARVIS responses will appear here..."
        )
        self.response_area.setMaximumHeight(190)

        centre_layout.addWidget(self.response_area)

        # COMMAND INPUT
        command_row = QHBoxLayout()
        command_row.setSpacing(12)

        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Say or type a command..."
        )
        self.command_input.setMinimumHeight(58)

        self.mic_button = QPushButton("♩")
        self.mic_button.setObjectName("micButton")
        self.mic_button.setFixedSize(60, 58)

        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("runButton")
        self.run_button.setFixedSize(80, 58)

        self.run_button.clicked.connect(self.send_message)
        self.command_input.returnPressed.connect(self.send_message)

        command_row.addWidget(self.command_input, 1)
        command_row.addWidget(self.mic_button)
        command_row.addWidget(self.run_button)

        centre_layout.addLayout(command_row)

        # QUICK ACTIONS
        quick_row = QHBoxLayout()
        quick_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        quick_row.setSpacing(10)

        for text in [
            "Start study mode",
            "Find my project",
            "Remind me in 10 min"
        ]:
            button = QPushButton(text)
            button.setObjectName("quickButton")
            quick_row.addWidget(button)

        centre_layout.addLayout(quick_row)
        centre_layout.addStretch(1)

        # RIGHT INFORMATION PANEL
        right_panel = QFrame()
        right_panel.setObjectName("rightPanel")
        right_panel.setFixedWidth(385)

        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(15, 20, 20, 20)
        right_layout.setSpacing(18)

        right_layout.addWidget(
            self.make_card(
                "ACTIVE TASK",
                "Dinner plan with Sajid",
                "STEP 2 OF 5  -  WAITING"
            )
        )

        right_layout.addWidget(
            self.make_card(
                "REMINDERS",
                "Get ready for dinner",
                "19:30"
            )
        )

        right_layout.addWidget(
            self.make_card(
                "BRAIN",
                "●  Current AI Model"
            )
        )

        right_layout.addWidget(
            self.make_card(
                "RECENT",
                "No recent activity"
            )
        )

        right_layout.addStretch()

        root.addWidget(sidebar)
        root.addWidget(centre, 1)
        root.addWidget(right_panel)



    def send_message(self):
        user_input = self.command_input.text().strip()

        if not user_input:
            return

        self.response_area.append(f"You: {user_input}")
        self.command_input.clear()

        self.run_button.setEnabled(False)
        self.command_input.setEnabled(False)

        self.worker = ChatWorker(user_input)

        self.worker.response_ready.connect(self.show_response)
        self.worker.error_occurred.connect(self.show_error)
        self.worker.finished.connect(self.worker_finished)

        self.worker.start()

    def show_response(self, answer):
        self.response_area.append(f"JARVIS: {answer}")

    def show_error(self, error):
        self.response_area.append(f"ERROR: {error}")

    def worker_finished(self):
        self.run_button.setEnabled(True)
        self.command_input.setEnabled(True)
        self.command_input.setFocus()
