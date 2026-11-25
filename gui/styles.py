ZENITH_STYLE = """
QMainWindow, QWidget {
    background-color: #0B0F17;
    color: #E2E8F0;
    font-family: "Segoe UI";
}

#sidebar {
    background-color: #0F1624;
    border-right: 1px solid #1E293B;
}

#brandTitle {
    color: #38BDF8;
    font-size: 16px;
    font-weight: bold;
    letter-spacing: 3px;
}

#brandSub {
    color: #64748B;
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 2px;
}

#navButton {
    background: transparent;
    color: #8494A7;
    border: none;
    border-left: 3px solid transparent;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 1.8px;
    text-align: left;
    padding-left: 18px;
}

#navButton:hover {
    color: #F1F5F9;
    background-color: #162032;
}

#navButton[active="true"] {
    background-color: #17253B;
    color: #38BDF8;
    border-left: 3px solid #38BDF8;
}

#greeting, #cardHeading, #sectionLabel {
    color: #94A3B8;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 2px;
}

#hudHeaderCard {
    background-color: #111928;
    border: 1px solid #1E2E46;
    border-radius: 18px;
}

#hudSubtitle {
    color: #34D399;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 1.5px;
}

#hudPill {
    background-color: #162033;
    color: #CBD5E1;
    border: 1px solid #26364F;
    border-radius: 10px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 1px;
}

#hudAccentPill {
    background-color: #0F293D;
    color: #38BDF8;
    border: 1px solid #1E4E6E;
    border-radius: 10px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 1px;
}

#pageTitle {
    color: #38BDF8;
    font-size: 22px;
    font-weight: bold;
    letter-spacing: 2px;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #121B2B;
    color: #F1F5F9;
    border: 1px solid #24344D;
    border-radius: 12px;
    padding: 8px 14px;
    font-size: 14px;
}

QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #38BDF8;
}

#commandDock {
    background-color: #111928;
    border: 1px solid #23344D;
    border-radius: 16px;
}

QLineEdit#dockInput {
    background-color: transparent;
    border: none;
    padding: 6px 10px;
    font-size: 14px;
    color: #F8FAFC;
}

QTextEdit#conversation {
    background-color: #0E1522;
    color: #E2E8F0;
    border: 1px solid #1D2B40;
    border-radius: 16px;
    padding: 14px;
    font-size: 14px;
}

#micButton, #quickButton, #secondaryButton {
    background-color: #162033;
    color: #CBD5E1;
    border: 1px solid #263752;
    border-radius: 11px;
    padding: 8px 14px;
    min-height: 22px;
    font-size: 12px;
    font-weight: bold;
}

#micButton:hover, #quickButton:hover, #secondaryButton:hover {
    border-color: #38BDF8;
    color: #F8FAFC;
    background-color: #1C2B42;
}

#micButton[recording="true"] {
    background-color: #7F1D1D;
    border-color: #F43F5E;
    color: #FFFFFF;
}

#runButton, #primaryButton {
    background-color: #38BDF8;
    color: #06131F;
    border: none;
    border-radius: 11px;
    padding: 8px 16px;
    min-height: 22px;
    font-size: 13px;
    font-weight: bold;
}

#runButton:hover, #primaryButton:hover {
    background-color: #67D3FF;
}

#dangerButton {
    background-color: #4C1D24;
    color: #FECDD3;
    border: 1px solid #881337;
    border-radius: 10px;
    padding: 8px 14px;
    min-height: 22px;
    font-size: 12px;
    font-weight: bold;
}

#dangerButton:hover {
    background-color: #6E2230;
}

#infoCard {
    background-color: #111928;
    border: 1px solid #1E2E46;
    border-radius: 15px;
}

#cardContent {
    color: #F1F5F9;
    font-size: 14px;
}

#cardDetail {
    color: #7DD3FC;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.7px;
}

QListWidget, QTableWidget {
    background-color: #101726;
    color: #E2E8F0;
    border: 1px solid #1E2D44;
    border-radius: 12px;
    padding: 6px;
    font-size: 13px;
    gridline-color: #1E2D44;
}

QListWidget::item {
    padding: 10px 10px;
    border-radius: 8px;
    margin-bottom: 4px;
}

QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #1B2D47;
    color: #38BDF8;
}

QHeaderView::section {
    background-color: #151F30;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #22324B;
    padding: 6px;
    font-weight: bold;
    font-size: 11px;
    letter-spacing: 1px;
}

QScrollArea {
    background: transparent;
    border: none;
}

QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 4px 0;
}

QScrollBar::handle:vertical {
    background: #273852;
    border-radius: 3px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #38BDF8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0px;
    background: transparent;
}

QCheckBox {
    color: #E2E8F0;
    spacing: 8px;
    font-size: 14px;
}

QLabel {
    background-color: transparent;
}

#rightPanel {
    background-color: transparent;
}
"""


JARVIS_STYLE = ZENITH_STYLE
