class RequestRouter:
    """Fast deterministic router with routine matching and agent tool routing."""

    def __init__(self, memory=None):
        self.memory = memory

    def classify(self, user_input: str) -> str:
        text = (user_input or "").lower().strip()

        if not text:
            return "conversation"

        # Pure greetings fast-path
        if text in {"hello", "hi", "hey", "hello zenith", "hi zenith", "hello z.e.n.i.t.h"}:
            return "conversation"

        # Explicit memory inspection
        if any(phrase in text for phrase in [
            "what do you remember",
            "show my memories",
            "my saved memories",
            "list memories",
        ]):
            return "memory"

        # Image pagination & search
        if text in {"more images", "show more images", "next images"}:
            return "more_images"

        if any(phrase in text for phrase in [
            "show me an image",
            "show me image",
            "show me a photo",
            "show me photo",
            "give me an image",
            "give me a photo",
            "find an image",
            "find me a photo",
            "search images",
            "search image",
            "display image",
            "display photo",
            "show image",
            "show photo",
        ]):
            return "image_search"

        # Routine trigger match from SQLite
        if self.memory is not None:
            routine = self.memory.match_routine(text)
            if routine:
                return "routine"

        # Requests suited for autonomous tool calling
        if any(phrase in text for phrase in [
            "find my file",
            "search my file",
            "find my folder",
            "search my folder",
            "find my project",
            "search files",
            "index folder",
            "open chrome",
            "open edge",
            "open browser",
            "open notepad",
            "open calculator",
            "open explorer",
            "open vscode",
            "open terminal",
            "open http",
            "open https",
            "launch ",
            "remind me",
            "set a reminder",
            "create reminder",
            "my reminders",
            "create task",
            "add task",
            "my tasks",
            "next step",
            "complete step",
            "clipboard",
            "system status",
            "ram usage",
            "disk space",
            "search web",
            "search the web",
            "look up",
            "latest news",
            "webpage",
            "web page",
            "website",
            "to do list",
            "todo list",
            "html",
            "build a ",
            "create a ",
            "make me ",
            "generate ",
            "save memory",
            "remember that",
        ]):
            return "agent_tools"

        return "conversation"
