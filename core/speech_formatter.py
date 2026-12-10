import re
from typing import Any, Dict, List, Optional

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|file:///)[^)]+\)")
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_WIN_PATH_RE = re.compile(r"\b[A-Za-z]:\\[^\s,;\"')]+")
_DURATION_PAREN_RE = re.compile(r"\(\s*\d{1,2}(?::\d{2}){1,2}\s*\)|\[\s*\d{1,2}(?::\d{2}){1,2}\s*\]")
_HASHTAG_RE = re.compile(r"#[\w-]+")
_LIST_PREFIX_RE = re.compile(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+")
_HEADING_PREFIX_RE = re.compile(r"(?m)^\s*#{1,6}\s+")


def clean_media_title(raw_title: str, max_len: int = 62) -> str:
    """Distill a noisy video/image title into clean natural speech without hashtags or URLs."""
    text = _URL_RE.sub("", raw_title or "")
    text = _DURATION_PAREN_RE.sub("", text)
    text = _HASHTAG_RE.sub("", text)
    # Keep primary segment before verbose pipe/double-slash channel suffixes when reasonable
    for sep in ("||", " | "):
        if sep in text:
            head = text.split(sep, 1)[0].strip()
            if len(head) >= 8:
                text = head
                break
    text = re.sub(r"[*_`~]+", "", text)
    text = " ".join(text.split()).strip(" -—|:,.")
    if len(text) > max_len:
        cut = text[:max_len].rsplit(" ", 1)[0].strip()
        text = cut or text[:max_len].strip()
    return text


def _extract_subject(answer: str, user_query: str) -> str:
    match = re.search(r"for\s+'([^']+)'", answer or "", re.IGNORECASE)
    if match:
        subj = match.group(1).strip()
        if subj:
            return subj
    q = (user_query or "").strip()
    q = re.sub(
        r"^(?:can you\s+|please\s+|jarvis\s+|zenith\s+)?(?:show|find|search|give|get|fetch|play|display)\s+(?:me\s+)?(?:a\s+|some\s+|the\s+)?(?:videos?|clips?|images?|photos?|pics?|pictures?|gifs?)\s+(?:of|for|about|on)?\s*",
        "",
        q,
        flags=re.IGNORECASE,
    ).strip(" ?.!,'\"")
    return q


def format_spoken_response(
    answer: str,
    intent: str = "",
    artifacts: Optional[List[Dict[str, Any]]] = None,
    user_query: str = "",
) -> str:
    """Convert rich UI/markdown/tool output into concise, intelligent J.A.R.V.I.S. speech."""
    raw = (answer or "").strip()
    arts = list(artifacts or [])
    norm_intent = (intent or "").strip().lower()

    if norm_intent == "video_search":
        videos = [a for a in arts if a.get("type") == "video"]
        if not videos:
            if "no videos" in raw.lower():
                subj = _extract_subject(raw, user_query)
                return f"I couldn't find any videos for {subj}." if subj else "I couldn't find any videos for that query."
        else:
            subj = _extract_subject(raw, user_query)
            top_title = clean_media_title(videos[0].get("title", ""))
            subj_phrase = f" on {subj}" if subj else ""
            if len(videos) == 1:
                if top_title:
                    return f"I found one video{subj_phrase}: {top_title}. Say play 1 to watch it."
                return f"I found one video{subj_phrase}. Say play 1 to watch it."
            lead = f", starting with {top_title}" if top_title else ""
            return f"Loaded {len(videos)} videos{subj_phrase}{lead}. Say play 1, or choose any clip on screen."

    if norm_intent in {"image_search", "more_images"}:
        images = [a for a in arts if a.get("type") == "image"]
        if images:
            subj = _extract_subject(raw, user_query)
            subj_phrase = f" for {subj}" if subj else ""
            noun = "image" if len(images) == 1 else "images"
            return f"Loaded {len(images)} {noun}{subj_phrase} on screen."

    if norm_intent == "play_video":
        plays = [a for a in arts if a.get("type") == "video_play"]
        if plays:
            idx = plays[0].get("index", 1)
            title = clean_media_title(plays[0].get("title", ""))
            return f"Playing video {idx}: {title}." if title else f"Playing video {idx} now."

    if norm_intent == "memory":
        if "don't have any saved" in raw.lower():
            return "You don't have any saved memories yet."
        count = len(re.findall(r"(?m)^\s*-\s*\[", raw))
        if count == 1:
            cleaned_mem = re.sub(r"\s*\(importance\s+\d+/\d+\)", "", raw)
            cleaned_mem = re.sub(r"-\s*\[[^\]]+\]\s*", "", cleaned_mem)
            return " ".join(cleaned_mem.split())
        if count > 1:
            return f"I've pulled up {count} saved memories on screen."

    # General conversation, tasks, routines, and agent_tools responses
    had_code = bool(_CODE_BLOCK_RE.search(raw))
    text = _CODE_BLOCK_RE.sub(" ", raw)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _URL_RE.sub("", text)
    text = _WIN_PATH_RE.sub("", text)
    text = _DURATION_PAREN_RE.sub("", text)
    text = _HEADING_PREFIX_RE.sub("", text)
    text = _LIST_PREFIX_RE.sub("", text)
    text = re.sub(r"[*_`>|]+", "", text)
    text = re.sub(r"\s*[—–-]+\s*(?=$|\n)", "", text)
    text = " ".join(text.split()).strip()

    if not text:
        return "I've prepared the code on screen." if had_code else "Done."

    # Keep spoken response crisp (up to 3 sentences / ~260 chars) like J.A.R.V.I.S.
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    picked: List[str] = []
    total_len = 0
    for sent in sentences:
        if len(picked) >= 3:
            break
        if picked and total_len + len(sent) + 1 > 260:
            break
        picked.append(sent)
        total_len += len(sent) + 1

    spoken = " ".join(picked) if picked else text
    if len(spoken) > 275:
        cut = spoken[:270].rsplit(" ", 1)[0].strip()
        spoken = (cut or spoken[:270].strip()).rstrip(",;:") + "."

    if had_code and "code" not in spoken.lower() and "screen" not in spoken.lower():
        if not spoken.endswith((".", "!", "?")):
            spoken += "."
        spoken += " The code is ready on screen."
    return spoken
