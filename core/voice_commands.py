from dataclasses import dataclass
import re
from typing import Optional

VOICE_COMMANDS_HELP_MD = """### Z.E.N.I.T.H Voice-Assisted Command Directory

- **Voice Session & Views:** `"Show chat"`, `"Show hologram"`, `"Commands"`, `"Switch visualizer"`, `"Stop talking"`, `"End voice"`
- **App Tabs:** `"Open Core"`, `"Open Tasks"`, `"Open Routines"`, `"Open Memory"`, `"Open Files"`, `"Open Brain"` *(or `"Open Settings"`)*
- **Media & Video Player:** `"Show video of LangGraph"`, `"Play 1"`, `"Play first"`, `"Close video"`, `"Open in browser"`, `"Show images of Iron Man"`, `"More images"`
- **Chat, Memory & Workspace:** `"Clear chat"`, `"Save memories"`, `"Discard memories"`, `"Open output"`, `"What do you remember?"`, `"Remember that ..."`
- **Tasks, Routines & Reminders:** `"Create a task ..."`, `"My tasks"`, `"Complete step"`, `"Remind me in 10 minutes to ..."`, `"Start study mode"`, `"Clear completed tasks"`
- **System, Themes, Clipboard & Web:** `"System status"`, `"Switch theme to Mark-85"`, `"Change theme"`, `"Explain what I copied"`, `"Open Chrome / Notepad"`, `"Enable/Disable voice reply"`
"""


@dataclass(frozen=True)
class VoiceAppAction:
    action: str
    payload: str = ""
    spoken_reply: str = ""


_NAV_TARGETS = {
    "CORE": ("core", "home", "dashboard", "main", "cockpit"),
    "TASKS": ("tasks", "task", "reminders", "reminder"),
    "ROUTINES": ("routines", "routine"),
    "MEMORY": ("memory", "memories"),
    "FILES": ("files", "file"),
    "BRAIN": ("brain", "settings", "setting", "preferences", "model"),
}

_NAV_VERBS_RE = re.compile(
    r"^(?:(?:open|go to|back to|switch to|show|view|launch)\s+(?:the\s+)?(?P<target>[a-z]+)(?:\s+(?:tab|page|screen|panel))?|(?P<h_target>[a-z]+)\s+(?:kholo|dikhao|tab|page))$",
    re.IGNORECASE,
)


def match_voice_app_command(text: str) -> Optional[VoiceAppAction]:
    """Match an explicit GUI/app control voice or typed command."""
    norm = " ".join((text or "").lower().strip(" .!?,\"'").split())
    if not norm:
        return None

    exact_map = {
        # Voice session & hologram controls
        "end voice": VoiceAppAction("end_voice", "", "Standing by."),
        "exit voice": VoiceAppAction("end_voice", "", "Standing by."),
        "close voice": VoiceAppAction("end_voice", "", "Standing by."),
        "stop listening": VoiceAppAction("end_voice", "", "Standing by."),
        "stand down": VoiceAppAction("end_voice", "", "Standing by."),
        "voice band karo": VoiceAppAction("end_voice", "", "Standing by."),

        "stop talking": VoiceAppAction("stop_speaking", "", ""),
        "stop speaking": VoiceAppAction("stop_speaking", "", ""),
        "be quiet": VoiceAppAction("stop_speaking", "", ""),
        "shut up": VoiceAppAction("stop_speaking", "", ""),
        "mute": VoiceAppAction("stop_speaking", "", ""),
        "chup raho": VoiceAppAction("stop_speaking", "", ""),

        "show chat": VoiceAppAction("show_chat", "", "Showing chat feed."),
        "open chat": VoiceAppAction("show_chat", "", "Showing chat feed."),
        "view chat": VoiceAppAction("show_chat", "", "Showing chat feed."),
        "chat dikhao": VoiceAppAction("show_chat", "", "Showing chat feed."),

        "show hologram": VoiceAppAction("show_hologram", "", "Returning to hologram core."),
        "jarvis mode": VoiceAppAction("show_hologram", "", "Returning to hologram core."),
        "voice view": VoiceAppAction("show_hologram", "", "Returning to hologram core."),
        "show jarvis": VoiceAppAction("show_hologram", "", "Returning to hologram core."),

        "switch visualizer": VoiceAppAction("cycle_visualizer", "", "Switched audio visualizer mode."),
        "change visualizer": VoiceAppAction("cycle_visualizer", "", "Switched audio visualizer mode."),
        "change waveform": VoiceAppAction("cycle_visualizer", "", "Switched audio visualizer mode."),
        "next visualizer": VoiceAppAction("cycle_visualizer", "", "Switched audio visualizer mode."),
        "cycle visualizer": VoiceAppAction("cycle_visualizer", "", "Switched audio visualizer mode."),

        # Chat, media, output & memory bar actions
        "clear chat": VoiceAppAction("clear_chat", "", "Conversation cleared."),
        "clear conversation": VoiceAppAction("clear_chat", "", "Conversation cleared."),
        "reset chat": VoiceAppAction("clear_chat", "", "Conversation cleared."),
        "chat saaf karo": VoiceAppAction("clear_chat", "", "Conversation cleared."),

        "close video": VoiceAppAction("close_video", "", "Closed video player."),
        "stop video": VoiceAppAction("close_video", "", "Closed video player."),
        "close player": VoiceAppAction("close_video", "", "Closed video player."),
        "video band karo": VoiceAppAction("close_video", "", "Closed video player."),

        "open in browser": VoiceAppAction("open_video_browser", "", "Opening video in your browser."),
        "open video in browser": VoiceAppAction("open_video_browser", "", "Opening video in your browser."),
        "watch in browser": VoiceAppAction("open_video_browser", "", "Opening video in your browser."),

        "open output": VoiceAppAction("open_output", "", "Opening the generated output."),
        "open generated file": VoiceAppAction("open_output", "", "Opening the generated output."),

        "save memories": VoiceAppAction("save_memories", "", "Saved proposed memories."),
        "save suggestions": VoiceAppAction("save_memories", "", "Saved proposed memories."),
        "discard memories": VoiceAppAction("discard_memories", "", "Dismissed memory suggestions."),
        "discard suggestions": VoiceAppAction("discard_memories", "", "Dismissed memory suggestions."),

        # Page & settings actions
        "clear completed tasks": VoiceAppAction("clear_completed_tasks", "", "Cleared completed tasks."),
        "remove completed tasks": VoiceAppAction("clear_completed_tasks", "", "Cleared completed tasks."),
        "clear file index": VoiceAppAction("clear_file_index", "", "Cleared local file index."),
        "clear indexed files": VoiceAppAction("clear_file_index", "", "Cleared local file index."),

        "enable voice reply": VoiceAppAction("enable_tts", "", "Voice replies enabled."),
        "turn on voice reply": VoiceAppAction("enable_tts", "", "Voice replies enabled."),
        "turn on tts": VoiceAppAction("enable_tts", "", "Voice replies enabled."),
        "disable voice reply": VoiceAppAction("disable_tts", "", "Voice replies turned off."),
        "turn off voice reply": VoiceAppAction("disable_tts", "", "Voice replies turned off."),
        "turn off tts": VoiceAppAction("disable_tts", "", "Voice replies turned off."),

        # Voice help directory
        "voice commands": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
        "show voice commands": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
        "what voice commands can i use": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
        "list voice commands": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
        "commands": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
        "voice help": VoiceAppAction("voice_help", "", "Displayed all voice-assisted commands in chat."),
    }

    if norm in exact_map:
        return exact_map[norm]

    nav_m = _NAV_VERBS_RE.match(norm)
    if nav_m:
        word = (nav_m.group("target") or nav_m.group("h_target") or "").lower()
        for page_name, aliases in _NAV_TARGETS.items():
            if word in aliases:
                return VoiceAppAction(
                    action="navigate",
                    payload=page_name,
                    spoken_reply=f"Opening {page_name.title()}.",
                )

    if norm in {"change theme", "switch theme", "next theme", "theme badlo"}:
        return VoiceAppAction(action="set_theme", payload="", spoken_reply="Switched color theme.")

    theme_m = re.match(
        r"^(?:(?:switch|change|set|use|apply|enable)\s+(?:the\s+)?(?:color\s+|ui\s+)?theme(?:\s+to)?\s+|)(?P<theme>arc[- ]reactor(?:\s+cyan)?|cyan|mark[- ]?85(?:\s+gold(?:\s*&\s*crimson)?)?|gold(?:\s*&\s*crimson)?|iron\s*man|obsidian(?:\s+minimal)?|minimal|neural\s+emerald|emerald)(?:\s+theme)?$",
        norm,
        re.IGNORECASE,
    )
    if theme_m:
        raw_theme = theme_m.group("theme").strip()
        return VoiceAppAction(
            action="set_theme",
            payload=raw_theme,
            spoken_reply=f"Applying {raw_theme} theme.",
        )

    return None
