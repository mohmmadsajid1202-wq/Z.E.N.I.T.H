from typing import Dict, List
from ddgs import DDGS


def web_search(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    clean = (query or "").strip()
    if not clean:
        return []
    with DDGS() as ddgs:
        raw = list(ddgs.text(clean, max_results=max(1, min(10, max_results))))
    results = []
    for item in raw:
        results.append({
            "title": item.get("title", ""),
            "href": item.get("href", ""),
            "body": item.get("body", ""),
        })
    return results
