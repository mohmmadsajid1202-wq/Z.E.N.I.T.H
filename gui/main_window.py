
import sys

from PySide6.QtWidgets import QApplication, QMainWindow
from gui.styles import JARVIS_STYLE
from gui.pages.core import CorePage


class JarvisWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("JARVIS")
        self.resize(1536, 900)
        self.setMinimumSize(1100, 700)

        self.setCentralWidget(CorePage())


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(JARVIS_STYLE)

    window = JarvisWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
