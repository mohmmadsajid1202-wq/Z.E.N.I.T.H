
JARVIS_STYLE = """
QMainWindow, QWidget {
    background-color: #2E2926;
    color: #DEDCDA;
    font-family: Segoe UI;
}

#sidebar {
    background-color: #37312C;
    border-right: 1px solid #4A413C;
}

#navButton {
    background: transparent;
    color: #888D8E;
    border: none;
    border-left: 3px solid transparent;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 2px;
}

#navButton[active="true"] {
    background-color: #4A413C;
    color: #CA9165;
    border-left: 3px solid #CA9165;
}

#greeting, #cardHeading {
    color: #888D8E;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 2px;
}

#listening {
    color: #CA9165;
    font-size: 75px;
}

#waveform {
    color: #CA9165;
    font-size: 35px;
    letter-spacing: 4px;
    padding: 12px;
}

QLineEdit {
    background-color: #332C29;
    color: #DEDCDA;
    border: 1px solid #4A413C;
    border-radius: 14px;
    padding: 0 18px;
    font-size: 16px;
}

QLineEdit:focus {
    border: 1px solid #CA9165;
}

#micButton, #quickButton {
    background-color: #332C29;
    color: #E3D6D0;
    border: 1px solid #4A413C;
    border-radius: 13px;
    padding: 10px;
}

#runButton {
    background-color: #CA9165;
    color: #2E2926;
    border: none;
    border-radius: 12px;
    font-size: 16px;
    font-weight: bold;
}

#runButton:hover {
    background-color: #E3D6D0;
}

#infoCard {
    background-color: #37312C;
    border: 1px solid #4A413C;
    border-radius: 17px;
}

#cardContent {
    color: #DEDCDA;
    font-size: 17px;
}

#cardDetail {
    color: #ABA896;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 1px;
}

QLabel {
    background-color: transparent;
}

#infoCard QLabel {
    background-color: transparent;
}

#rightPanel {
    background-color: transparent;
}
"""
