from dataclasses import dataclass, replace
from typing import Dict, List


@dataclass(frozen=True)
class ThemePalette:
    """Color tokens shared across QSS stylesheets, chat HTML, and custom HUD visualizers."""

    name: str
    bg_app: str
    bg_sidebar: str
    bg_card: str
    bg_surface: str
    bg_elevated: str
    bg_input: str
    bg_hover: str
    bg_selected: str
    border: str
    border_strong: str
    accent: str
    accent_bright: str
    accent_secondary: str
    accent_tint: str
    accent_hover: str
    text_primary: str
    text_muted: str
    text_dim: str
    text_on_accent: str
    status_ready: str
    listening: str
    thinking: str
    badge_accent: str
    danger_bg: str
    danger_hover: str
    danger_border: str
    danger_text: str
    core_fill: str
    listening_core_fill: str


from gui.hud import EXTRA_QSS, HUD_THEME

DEFAULT_THEME = "Arc-Reactor Cyan"

THEMES: Dict[str, ThemePalette] = {
    "Arc-Reactor Cyan": ThemePalette(
        name="Arc-Reactor Cyan",
        bg_app="#0B0F17",
        bg_sidebar="#0F1624",
        bg_card="#111928",
        bg_surface="#0E1522",
        bg_elevated="#162033",
        bg_input="#121B2B",
        bg_hover="#1C2B42",
        bg_selected="#1B2D47",
        border="#1E2E46",
        border_strong="#263752",
        accent="#38BDF8",
        accent_bright="#7DD3FC",
        accent_secondary="#6366F1",
        accent_tint="#0F293D",
        accent_hover="#67D3FF",
        text_primary="#F1F5F9",
        text_muted="#94A3B8",
        text_dim="#64748B",
        text_on_accent="#06131F",
        status_ready="#34D399",
        listening="#F43F5E",
        thinking="#A78BFA",
        badge_accent="#A78BFA",
        danger_bg="#4C1D24",
        danger_hover="#6E2230",
        danger_border="#881337",
        danger_text="#FECDD3",
        core_fill="#0E1A2B",
        listening_core_fill="#3F1220",
    ),
    "Mark-85 Gold & Crimson": ThemePalette(
        name="Mark-85 Gold & Crimson",
        bg_app="#110A0C",
        bg_sidebar="#180D11",
        bg_card="#1D1115",
        bg_surface="#150C0F",
        bg_elevated="#28161C",
        bg_input="#211217",
        bg_hover="#331B23",
        bg_selected="#3A1D25",
        border="#3C2029",
        border_strong="#542B37",
        accent="#F59E0B",
        accent_bright="#FDE68A",
        accent_secondary="#EF4444",
        accent_tint="#381D0D",
        accent_hover="#FBBF24",
        text_primary="#FAF5F0",
        text_muted="#CBD5E1",
        text_dim="#9CA3AF",
        text_on_accent="#1E0E02",
        status_ready="#FBBF24",
        listening="#FB7185",
        thinking="#FB923C",
        badge_accent="#FB7185",
        danger_bg="#58141E",
        danger_hover="#7A1D2B",
        danger_border="#BE123C",
        danger_text="#FFE4E6",
        core_fill="#221015",
        listening_core_fill="#4A121C",
    ),
    "Obsidian Minimal": ThemePalette(
        name="Obsidian Minimal",
        bg_app="#09090B",
        bg_sidebar="#101014",
        bg_card="#141418",
        bg_surface="#0E0E12",
        bg_elevated="#1C1C22",
        bg_input="#16161B",
        bg_hover="#25252D",
        bg_selected="#272730",
        border="#27272F",
        border_strong="#363642",
        accent="#E4E4E7",
        accent_bright="#FAFAFA",
        accent_secondary="#94A3B8",
        accent_tint="#22222A",
        accent_hover="#FFFFFF",
        text_primary="#F4F4F5",
        text_muted="#A1A1AA",
        text_dim="#71717A",
        text_on_accent="#09090B",
        status_ready="#34D399",
        listening="#FB7185",
        thinking="#D4D4D8",
        badge_accent="#A1A1AA",
        danger_bg="#3B151B",
        danger_hover="#571D26",
        danger_border="#881337",
        danger_text="#FECDD3",
        core_fill="#16161B",
        listening_core_fill="#3B121B",
    ),
    "Neural Emerald": ThemePalette(
        name="Neural Emerald",
        bg_app="#070E0D",
        bg_sidebar="#0B1513",
        bg_card="#0E1B18",
        bg_surface="#0A1412",
        bg_elevated="#142622",
        bg_input="#101F1B",
        bg_hover="#1A332D",
        bg_selected="#183830",
        border="#1B3832",
        border_strong="#244B43",
        accent="#10B981",
        accent_bright="#6EE7B7",
        accent_secondary="#06B6D4",
        accent_tint="#0B2E26",
        accent_hover="#34D399",
        text_primary="#ECFDF5",
        text_muted="#94A3B8",
        text_dim="#64748B",
        text_on_accent="#031A12",
        status_ready="#34D399",
        listening="#F43F5E",
        thinking="#2DD4BF",
        badge_accent="#38BDF8",
        danger_bg="#4C1D24",
        danger_hover="#6E2230",
        danger_border="#881337",
        danger_text="#FECDD3",
        core_fill="#0A1E19",
        listening_core_fill="#3F1220",
    ),
}

THEMES["Deep Space HUD"] = replace(
    THEMES["Arc-Reactor Cyan"], name="Deep Space HUD", bg_app="#03060D", bg_sidebar="#050B16",
    bg_card="#0A1628", bg_surface="#071120", bg_elevated="#0E2036", bg_input="#050D1A",
    border="#12324A", border_strong="#1C4560", accent="#22E4FF", accent_bright="#9AF3FF",
    thinking="#FFB02E", text_primary="#E6F7FF", text_muted="#7F9BB8")

AVAILABLE_THEMES: List[str] = list(THEMES.keys())


def resolve_theme_name(name: str | None) -> str:
    """Resolve exact or alias theme names into a valid palette key."""
    clean = " ".join((name or "").lower().strip().split())
    if not clean:
        return DEFAULT_THEME
    for key in AVAILABLE_THEMES:
        if key.lower() == clean:
            return key
    aliases = {
        "cyan": "Arc-Reactor Cyan",
        "arc reactor": "Arc-Reactor Cyan",
        "arc-reactor": "Arc-Reactor Cyan",
        "default": "Arc-Reactor Cyan",
        "gold": "Mark-85 Gold & Crimson",
        "crimson": "Mark-85 Gold & Crimson",
        "mark 85": "Mark-85 Gold & Crimson",
        "mark-85": "Mark-85 Gold & Crimson",
        "iron man": "Mark-85 Gold & Crimson",
        "obsidian": "Obsidian Minimal",
        "minimal": "Obsidian Minimal",
        "stealth": "Obsidian Minimal",
        "emerald": "Neural Emerald",
        "green": "Neural Emerald",
        "matrix": "Neural Emerald",
    }
    for alias, target in aliases.items():
        if alias in clean:
            return target
    return DEFAULT_THEME


def get_theme_palette(name: str | None = None) -> ThemePalette:
    return THEMES[resolve_theme_name(name)]


def _base_style(theme_name: str | None = None) -> str:
    """Build full Qt stylesheet driven by the selected ThemePalette."""
    p = get_theme_palette(theme_name)
    return f"""
QMainWindow, QWidget {{
    background-color: {p.bg_app};
    color: {p.text_primary};
    font-family: "Segoe UI";
}}

QToolTip {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.accent};
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
}}

#sidebar {{
    background-color: {p.bg_sidebar};
    border-right: 1px solid {p.border};
}}

#brandTitle {{
    color: {p.accent};
    font-size: 16px;
    font-weight: bold;
    letter-spacing: 3px;
}}

#brandSub {{
    color: {p.text_dim};
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 2px;
}}

#navButton {{
    background: transparent;
    color: {p.text_muted};
    border: none;
    border-left: 3px solid transparent;
    font-size: 12px;
    font-weight: bold;
    letter-spacing: 1.6px;
    text-align: left;
    padding-left: 16px;
}}

#navButton:hover {{
    color: {p.text_primary};
    background-color: {p.bg_elevated};
}}

#navButton[active="true"] {{
    background-color: {p.bg_selected};
    color: {p.accent};
    border-left: 3px solid {p.accent};
}}

#greeting, #cardHeading, #sectionLabel {{
    color: {p.text_muted};
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 2px;
}}

#hudHeaderCard {{
    background-color: {p.bg_card};
    border: 1px solid {p.border};
    border-radius: 16px;
}}

#hudSubtitle {{
    color: {p.status_ready};
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 1.4px;
}}

#hudPill {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.9px;
}}

#hudAccentPill {{
    background-color: {p.accent_tint};
    color: {p.accent};
    border: 1px solid {p.border_strong};
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.9px;
}}

#pageTitle {{
    color: {p.accent};
    font-size: 21px;
    font-weight: bold;
    letter-spacing: 2px;
}}

QLineEdit, QComboBox, QSpinBox {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 11px;
    padding: 7px 12px;
    font-size: 13px;
}}

QLineEdit:focus, QComboBox:focus, QTextEdit:focus {{
    border: 1px solid {p.accent};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    selection-background-color: {p.bg_selected};
    selection-color: {p.accent};
    outline: none;
}}

#commandDock {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_strong};
    border-radius: 15px;
}}

QLineEdit#dockInput {{
    background-color: transparent;
    border: none;
    padding: 6px 10px;
    font-size: 14px;
    color: {p.text_primary};
}}

QTextEdit#conversation {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 15px;
    padding: 14px;
    font-size: 14px;
}}

#micButton, #quickButton, #secondaryButton, #chipButton {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 10px;
    padding: 7px 12px;
    min-height: 20px;
    font-size: 12px;
    font-weight: bold;
}}

#micButton:hover, #quickButton:hover, #secondaryButton:hover, #chipButton:hover, #videoThumbButton:hover {{
    border-color: {p.accent};
    color: {p.accent_bright};
    background-color: {p.bg_hover};
}}

#micButton[recording="true"] {{
    background-color: {p.danger_bg};
    border-color: {p.listening};
    color: #FFFFFF;
}}

#videoThumbButton {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    border-radius: 11px;
    padding: 4px;
    font-size: 11px;
    font-weight: bold;
}}

#artifactMedia {{
    background-color: {p.bg_card};
    border: 1px solid {p.border};
    border-radius: 10px;
    padding: 3px;
}}

#runButton, #primaryButton {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border: none;
    border-radius: 10px;
    padding: 7px 15px;
    min-height: 20px;
    font-size: 13px;
    font-weight: bold;
}}

#runButton:hover, #primaryButton:hover {{
    background-color: {p.accent_hover};
}}

#dangerButton {{
    background-color: {p.danger_bg};
    color: {p.danger_text};
    border: 1px solid {p.danger_border};
    border-radius: 10px;
    padding: 7px 13px;
    min-height: 20px;
    font-size: 12px;
    font-weight: bold;
}}

#dangerButton:hover {{
    background-color: {p.danger_hover};
}}

#infoCard {{
    background-color: {p.bg_card};
    border: 1px solid {p.border};
    border-radius: 14px;
}}

#cardContent {{
    color: {p.text_primary};
    font-size: 14px;
}}

#cardDetail {{
    color: {p.accent_bright};
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.7px;
}}

QListWidget, QTableWidget {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 12px;
    padding: 6px;
    font-size: 13px;
    gridline-color: {p.border};
}}

QListWidget::item {{
    padding: 9px 10px;
    border-radius: 8px;
    margin-bottom: 4px;
}}

QListWidget::item:selected, QTableWidget::item:selected {{
    background-color: {p.bg_selected};
    color: {p.accent};
}}

QHeaderView::section {{
    background-color: {p.bg_elevated};
    color: {p.text_muted};
    border: none;
    border-bottom: 1px solid {p.border_strong};
    padding: 6px;
    font-weight: bold;
    font-size: 11px;
    letter-spacing: 1px;
}}

QSplitter::handle {{
    background-color: {p.border};
    width: 2px;
    margin: 4px 2px;
}}

QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollBar:vertical, QScrollBar:horizontal {{
    background: transparent;
    width: 7px;
    height: 7px;
    margin: 2px;
}}

QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {p.border_strong};
    border-radius: 3px;
    min-height: 24px;
    min-width: 24px;
}}

QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background: {p.accent};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    height: 0px;
    width: 0px;
    background: transparent;
}}

QCheckBox {{
    color: {p.text_primary};
    spacing: 8px;
    font-size: 13px;
}}

QLabel {{
    background-color: transparent;
}}

#rightPanel {{
    background-color: transparent;
}}
"""




def build_zenith_style(theme_name: str | None = None) -> str:
    css = _base_style(theme_name)
    if resolve_theme_name(theme_name) == HUD_THEME:
        # let the painted grid show through plain containers
        css = css.replace("QMainWindow, QWidget {\n    background-color: #03060D;",
                          "QMainWindow, QWidget {\n    background-color: transparent;", 1)
        css += EXTRA_QSS + "QMainWindow, QMessageBox, QMenu, QAbstractItemView { background-color: #03060D; }"
    return css


ZENITH_STYLE = build_zenith_style(DEFAULT_THEME)
