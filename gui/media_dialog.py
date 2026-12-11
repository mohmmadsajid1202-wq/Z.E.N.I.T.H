"""Pop-up viewer for images and GIFs. Close with the button, the X or Esc."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImageReader, QMovie, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


def open_media(parent, path: str, title: str = ""):
    dialog = QDialog(parent.window())
    dialog.setWindowTitle(title or "Z.E.N.I.T.H Viewer")
    dialog.setStyleSheet("QDialog { background-color: #03060D; }")
    area = parent.window().size()
    limit = QSize(int(area.width() * 0.85), int(area.height() * 0.8))

    view = QLabel()
    view.setAlignment(Qt.AlignmentFlag.AlignCenter)
    size = QImageReader(path).size()
    if size.width() > limit.width() or size.height() > limit.height():
        size.scale(limit, Qt.AspectRatioMode.KeepAspectRatio)

    if path.lower().endswith(".gif"):
        movie = QMovie(path, parent=dialog)
        movie.setScaledSize(size)
        view.setMovie(movie)
        movie.start()
    else:
        view.setPixmap(QPixmap(path).scaled(
            size, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    close = QPushButton("Close")
    close.setObjectName("secondaryButton")
    close.clicked.connect(dialog.accept)

    layout = QVBoxLayout(dialog)
    layout.addWidget(view, 1)
    layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
    dialog.exec()
    dialog.deleteLater()


def make_clickable(label, path: str, title: str = ""):
    label.setCursor(Qt.CursorShape.PointingHandCursor)

    def on_release(event):
        if event.button() == Qt.MouseButton.LeftButton:
            open_media(label, path, title)

    label.mouseReleaseEvent = on_release
