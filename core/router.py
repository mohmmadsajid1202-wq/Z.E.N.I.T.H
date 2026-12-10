import re
from typing import Dict, Optional, Tuple

from tools.image_search import clean_query
from tools.video_search import clean_video_query

_NEGATION_WORDS = {
    "not", "no", "never", "dont", "don't", "do", "doesnt", "doesn't",
    "didnt", "didn't", "wont", "won't", "cant", "can't", "cannot",
    "without", "avoid", "stop", "cancel", "skip", "ignore", "neglect",
}

_GREETINGS = {
    "hello", "hi", "hey", "hello zenith", "hi zenith", "hello z.e.n.i.t.h",
    "good morning", "good afternoon", "good evening",
}

CASUAL_ACKS = {
    "ok", "okay", "k", "yes", "no", "y", "n",
    "thanks", "thank you", "thx", "cool", "nice", "good", "great",
    "awesome", "bye", "goodbye", "exit", "clear",
}

_META_PREFIXES = (
    "what can you",
    "what are you able",
    "how do you",
    "how can you",
    "how does your",
    "why did you",
    "i asked ",
    "not what ",
    "i meant ",
    "explain how you",
    "tell me how you",
)

_PRIVATE_PHRASES = (
    "don't save this",
    "dont save this",
    "do not save this",
    "don't remember this",
    "dont remember this",
    "do not remember this",
    "don't store",
    "dont store",
    "off the record",
    "keep this private",
    "private mode",
)

_REFINEMENT_STARTERS = (
    "with ", "in ", "wearing ", "on ", "at ", "without ",
    "as ", "only ", "add ", "remove ", "change ", "update ", "make it ",
    "make ", "set it ", "instead ", "also ", "and ",
    "now ", "try ", "show ", "open it", "open that", "save it",
    "save that", "delete it", "cancel it",
)

_NON_MEDIA_CHAT_STARTERS = (
    "what ", "why ", "how ", "who ", "when ", "where ",
    "explain ", "define ", "write ", "code ", "solve ", "tell me ",
)

_IMAGE_MORE_WORDS = {"more", "next", "another", "more please", "next batch", "show more"}
_MODIFIER_PREPOSITIONS = ("with ", "in ", "wearing ", "at ", "on ", "without ")
_MEDIA_ATTR_WORDS = {
    "white", "black", "red", "blue", "green", "yellow", "pink", "purple",
    "gold", "silver", "orange", "grey", "gray", "brown", "dark", "light",
    "colour", "color", "front", "back", "side", "inside",
    "wallpaper", "hd", "4k", "short", "medium", "long", "gif", "animated",
}

# Clean regex-based intent matchers (handles natural phrasing variations)
_MEMORY_RE = re.compile(
    r"\b(?:what do you remember|show\s+(?:me\s+)?my\s+memor(?:y|ies)|my\s+saved\s+memor(?:y|ies)|list\s+(?:my\s+)?memor(?:y|ies))\b"
)
_MORE_IMAGES_RE = re.compile(r"^(?:more|show more|next)\s+(?:images?|photos?|pics?|gifs?)$")
_PLAY_VIDEO_RE = re.compile(
    r"\b(?:"
    r"(?:play|watch|open|chalao)\s+(?:the\s+)?(?:video\s+)?(?:number\s+)?(?:#?\d+|first|second|third|fourth|fifth|pehla|pehle|doosra|dusra|teesra|tisra)(?:\s+(?:video|clip|one|wala))?|"
    r"(?:pehla|pehle|doosra|dusra|teesra|tisra|first|second|third)\s+(?:wala\s+)?(?:video\s+)?(?:play|chalao|open)"
    r")\b"
)
_VIDEO_SEARCH_RE = re.compile(
    r"\b(?:(?:show|give|find|search|play|watch|get|fetch|display)\b.*\b(?:videos?|clips?)|(?:videos?|clips?)\b.*\b(?:dikhao|chalao|show|find|search))\b"
)
_IMAGE_SEARCH_RE = re.compile(
    r"\b(?:(?:show|give|find|search|get|fetch|send|display)\b.*\b(?:images?|photos?|pics?|pictures?|gifs?|wallpapers?)|(?:images?|photos?|pics?|pictures?|gifs?|wallpapers?)\b.*\b(?:dikhao|bhejo|show|find))\b"
)
_AGENT_TOOLS_RE = re.compile(
    r"\b(?:"
    r"(?:find|search|index|open)\s+(?:my\s+)?(?:files?|folders?|project)|"
    r"open\s+(?:chrome|edge|browser|notepad|calculator|explorer|vscode|terminal|https?://)|"
    r"launch\s+\w+|"
    r"remind\s+me|(?:set|create)\s+(?:a\s+)?(?:reminder|timer)|my\s+reminders|"
    r"(?:create|add|list|show)\s+(?:a\s+)?tasks?|my\s+tasks|next\s+step|complete\s+step|"
    r"clipboard|system\s+status|ram\s+usage|disk\s+space|"
    r"active\s+window|what\s+app\s+is\s+open|open\s+windows|"
    r"copy\s+.*?\bto\s+clipboard|"
    r"(?:search\s+(?:the\s+)?web|look\s+up|latest\s+news)|"
    r"(?:build|create|make|generate|update|edit)\s+(?:me\s+)?(?:a\s+|an\s+)?.*?\b(?:webpage|web\s*page|website|todo|to-do|html|game|app|script)|"
    r"(?:save\s+memory|remember\s+that|forget\s+|delete\s+memory|remove\s+memory)"
    r")\b"
)


_DESKTOP_CONTEXT_EXPLICIT_RE = re.compile(
    r"\b(?:clipboard|what\s+i\s+copied|copied\s+text|active\s+window|current\s+window|open\s+windows|on\s+my\s+screen)\b"
)
_DESKTOP_COPILOT_RE = re.compile(
    r"\b(?:explain|fix|debug|review|refactor|summarize|summarise|reply|respond|rewrite|translate|format|check|analyze|analyse)\s+"
    r"(?:this|that|it|this\s+error|this\s+code|this\s+message|this\s+email|this\s+text|above)\b"
)


def needs_desktop_context(text: str, last_context: Optional[Dict] = None) -> bool:
    """Return True when the prompt relies on clipboard or active-window context."""
    lowered = " ".join((text or "").lower().strip().split())
    if not lowered or is_private_request(lowered):
        return False
    if _DESKTOP_CONTEXT_EXPLICIT_RE.search(lowered):
        return True
    if _DESKTOP_COPILOT_RE.search(lowered):
        # Don't hijack an active project/media follow-up like "fix it" right after building a webpage
        last_intent = (last_context or {}).get("intent", "")
        if last_intent in {"image_search", "more_images", "video_search", "play_video"} and "error" not in lowered and "code" not in lowered:
            return False
        if (last_context or {}).get("project") and re.search(r"\b(?:it|that)\b", lowered) and "error" not in lowered:
            return False
        return True
    return False


def is_private_request(text: str) -> bool:
    lowered = (text or "").lower()
    return any(phrase in lowered for phrase in _PRIVATE_PHRASES)


def is_meta_question(text: str) -> bool:
    lowered = " ".join((text or "").lower().strip().split())
    if not lowered:
        return False
    if any(lowered.startswith(prefix) for prefix in _META_PREFIXES):
        return True
    return bool(re.search(r"\b(i asked|not what|rather than|instead of)\b", lowered))


def is_casual_ack(text: str) -> bool:
    return " ".join((text or "").lower().strip().split()) in CASUAL_ACKS


def _is_match_negated(text: str, match_start: int) -> bool:
    prefix = text[:match_start]
    clause = re.split(r"[,;.\n]", prefix)[-1]
    words = re.findall(r"[a-z']+", clause)[-5:]
    if not any(w in _NEGATION_WORDS for w in words):
        return False
    if "do" in words and "not" not in words and not any(
        w in words
        for w in ("dont", "don't", "never", "no", "stop", "without", "avoid", "cancel", "skip", "ignore", "neglect")
    ):
        return False
    return True


def _regex_active(pattern: re.Pattern, text: str) -> bool:
    match = pattern.search(text)
    return bool(match and not _is_match_negated(text, match.start()))


def _merge_media_refinement(base_subject: str, last_subject: str, modifier: str) -> str:
    base = (base_subject or last_subject or "").strip()
    mod = (modifier or "").strip()
    if not base:
        return mod
    lower_mod = mod.lower()
    mod_words = set(re.findall(r"[a-z0-9]+", lower_mod))
    if any(lower_mod.startswith(prep) for prep in _MODIFIER_PREPOSITIONS) or bool(mod_words & _MEDIA_ATTR_WORDS):
        return f"{base} {mod}".strip()
    prev = (last_subject or base).strip()
    return f"{prev} {mod}".strip()


def _extract_trailing_media_refinement(raw_text: str, media_kind: str) -> Optional[str]:
    """Detect refinement + trailing media command, e.g. 'white colour show image' or 'show me gif'."""
    cleaner = clean_video_query if media_kind == "video" else clean_query
    stripped = cleaner(raw_text)
    lowered = raw_text.lower().strip()
    if not stripped:
        if media_kind == "image" and re.search(r"\b(?:gifs?|wallpapers?)\b", lowered):
            return "as gif" if "gif" in lowered else "wallpaper"
        return None
    if stripped.lower() == lowered:
        return None
    if re.search(
        r"\b(?:image|images|photo|photos|pic|pics|picture|pictures|gif|gifs|video|videos|clip|clips)\s+(?:of|for)\b",
        lowered,
    ):
        return None
    words = re.findall(r"[a-z0-9]+", stripped.lower())
    if len(words) <= 3 and (
        lowered.endswith(("image", "images", "photo", "photos", "pic", "pics", "gif", "gifs", "video", "videos"))
        or bool(set(words) & _MEDIA_ATTR_WORDS)
        or any(stripped.lower().startswith(p) for p in _MODIFIER_PREPOSITIONS)
    ):
        return stripped
    return None


_NON_FOLLOWUP_VERBS = {
    "open", "launch", "close", "exit", "quit", "stop", "cancel", "help",
    "trigger", "create", "delete", "remove", "run", "check", "fix", "debug",
    "test", "build", "make", "write", "remind", "search", "find",
}


def _looks_like_followup(text: str) -> bool:
    lowered = " ".join((text or "").lower().strip().split())
    if not lowered or is_casual_ack(lowered) or is_meta_question(lowered) or "_" in lowered:
        return False
    tokens = re.findall(r"[a-z0-9']+", lowered)
    if not tokens:
        return False
    if any(t in _NEGATION_WORDS for t in tokens) and not lowered.startswith("without "):
        return False
    if any(lowered.startswith(starter) for starter in _REFINEMENT_STARTERS):
        return True
    if re.search(r"\b(it|that|this|them|those)\b", lowered) and len(lowered.split()) <= 7:
        return True
    if (
        len(tokens) <= 4
        and not lowered.endswith("?")
        and not any(lowered.startswith(p) for p in _NON_MEDIA_CHAT_STARTERS)
        and not any(t in _NON_FOLLOWUP_VERBS for t in tokens)
    ):
        return True
    return False


class RequestRouter:
    """Clean 4-stage intent & follow-up resolver:
    1) Greetings / meta / negation guards
    2) Regex standalone intent matching
    3) Unified media & workspace follow-up resolution
    4) Conversational fast-path fallback
    """

    def __init__(self, memory=None):
        self.memory = memory

    def _classify_standalone(self, text: str) -> Optional[str]:
        if not text or text in _GREETINGS or is_meta_question(text):
            return "conversation"

        if _regex_active(_MEMORY_RE, text):
            return "memory"

        if _MORE_IMAGES_RE.match(text):
            return "more_images"

        if _regex_active(_PLAY_VIDEO_RE, text):
            return "play_video"

        if _regex_active(_VIDEO_SEARCH_RE, text):
            return "video_search"

        if _regex_active(_IMAGE_SEARCH_RE, text):
            return "image_search"

        if self.memory is not None:
            routine = self.memory.match_routine(text)
            if routine:
                trigger = (routine.get("trigger_phrase") or routine.get("name") or "").lower()
                idx = text.find(trigger) if trigger else -1
                if idx >= 0 and not _is_match_negated(text, idx):
                    return "routine"

        if _regex_active(_AGENT_TOOLS_RE, text):
            return "agent_tools"

        return None

    def resolve(
        self,
        user_input: str,
        last_context: Optional[Dict] = None,
    ) -> Tuple[str, str]:
        """Resolve (intent, resolved_query) from current text and prior session context."""
        raw = (user_input or "").strip()
        text = " ".join(raw.lower().split())
        ctx = last_context or {}
        last_intent = ctx.get("intent", "")

        standalone = self._classify_standalone(text)

        # Stage 3a: Standalone media command that is actually a refinement of current subject
        if standalone == "image_search" and last_intent in {"image_search", "more_images"}:
            ref = _extract_trailing_media_refinement(raw, "image")
            if ref:
                return "image_search", _merge_media_refinement(ctx.get("base_subject", ""), ctx.get("subject", ""), ref)

        if standalone == "video_search" and last_intent in {"video_search", "play_video"}:
            ref = _extract_trailing_media_refinement(raw, "video")
            if ref:
                return "video_search", _merge_media_refinement(ctx.get("base_subject", ""), ctx.get("subject", ""), ref)

        if standalone is not None:
            return standalone, raw

        # Stage 3b: Elliptical / short follow-ups without repeating the command verb
        if last_intent in {"image_search", "more_images"}:
            if text in _IMAGE_MORE_WORDS:
                return "more_images", raw
            if _looks_like_followup(raw) and not any(text.startswith(p) for p in _NON_MEDIA_CHAT_STARTERS):
                return "image_search", _merge_media_refinement(ctx.get("base_subject", ""), ctx.get("subject", ""), raw)

        if last_intent in {"video_search", "play_video"}:
            if re.match(r"^(play|watch|open)\b", text) and (
                re.search(r"\b(\d+|first|second|third|fourth|fifth)\b", text)
                or text in {"play", "watch", "open", "play it", "watch it"}
            ):
                return "play_video", raw
            if _looks_like_followup(raw) and not any(text.startswith(p) for p in _NON_MEDIA_CHAT_STARTERS):
                return "video_search", _merge_media_refinement(ctx.get("base_subject", ""), ctx.get("subject", ""), raw)

        if last_intent in {"agent_tools", "routine"} and _looks_like_followup(raw):
            return "agent_tools", raw

        return "conversation", raw

    def classify(self, user_input: str, last_context: Optional[Dict] = None) -> str:
        intent, _resolved = self.resolve(user_input, last_context=last_context)
        return intent
