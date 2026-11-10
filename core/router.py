
class RequestRouter:

    def classify(self, user_input):

        text = user_input.lower().strip()

        # Conversation
        if text in ["hello", "hi", "hey", "hello jarvis"]:
            return "conversation"

        # Memory
        if any(phrase in text for phrase in [
            "what do you remember",
            "show my memories",
            "my saved memories"
        ]):
            return "memory"
        # More images

        if text in ["more images", "show more images", "next images"]:
            return "more_images"
        
        # Image search requests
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
            "display photo"
            "show image",
            "show photo"
        ]):
            return "image_search"

        # File operations
        if any(word in text for word in [
            "find my file",
            "search my file",
            "find my folder",
            "search my folder"
        ]):
            return "file_search"

        # Application operations
        if any(word in text for word in [
            "open chrome",
            "open browser",
            "open notepad",
            "open calculator"
        ]):
            return "application"

        # Reminders
        if any(word in text for word in [
            "remind me",
            "set a reminder",
            "create reminder"
        ]):
            return "reminder"

        # Default
        return "conversation"
