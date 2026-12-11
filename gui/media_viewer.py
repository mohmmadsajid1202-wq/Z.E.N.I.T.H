"""In-window viewer for images and GIFs, laid out like the video player."""
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImageReader, QKeySequence, QMovie, QPixmap, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout


class InlineImageViewer(QFrame):
    def __init__(self, on_toggle):
        super().__init__()
        self.setObjectName("infoCard")
        self.on_toggle = on_toggle
        self._pix, self._movie, self._source = QPixmap(), None, QSize()
        self.title = QLabel()
        self.title.setObjectName("cardDetail")
        close = QPushButton("Close")
        close.setObjectName("dangerButton")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close_media)
        QShortcut(QKeySequence("Esc"), self).activated.connect(self.close_media)

        self.view = QLabel()
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # ignore the picture's own size so it never pushes the layout around
        self.view.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

        header = QHBoxLayout()
        header.addWidget(self.title, 1)
        header.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addWidget(self.view, 1)
        self.setVisible(False)

    def show_media(self, path: str, title: str = ""):
        self._reset()
        self.title.setText((title or "Image")[:72])
        if path.lower().endswith(".gif"):
            self._movie = QMovie(path, parent=self)
            self._source = QImageReader(path).size()
            self.view.setMovie(self._movie)
            self._movie.start()
        else:
            self._pix = QPixmap(path)
        self.on_toggle(True)
        self.setVisible(True)
        QTimer.singleShot(0, self._fit)

    def close_media(self):
        if self.isHidden():
            return
        self._reset()
        self.setVisible(False)
        self.on_toggle(False)

    def _reset(self):
        if self._movie:
            self._movie.stop()
        self.view.clear()
        self._pix, self._movie = QPixmap(), None

    def _fit(self):
        box = self.view.size()
        if self._movie and self._source.isValid():
            self._movie.setScaledSize(self._source.scaled(box, Qt.AspectRatioMode.KeepAspectRatio))
        elif not self._pix.isNull():
            self.view.setPixmap(self._pix.scaled(
                box, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit)


def make_clickable(label, on_click):
    label.setCursor(Qt.CursorShape.PointingHandCursor)

    def on_release(event):
        if event.button() == Qt.MouseButton.LeftButton:
            on_click()

    label.mouseReleaseEvent = on_release
