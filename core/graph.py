
from langgraph.graph import StateGraph, START, END

from core.state import JarvisState
from core.brain import JarvisBrain
from core.router import RequestRouter
from memory_system.manager import MemoryManager
from tools.image_search import show_images, show_more_images


brain = JarvisBrain()
router = RequestRouter()
memory = MemoryManager()

memory.initialize()


def understand_request(state: JarvisState):
    intent = router.classify(state["user_input"])
    return {"intent": intent}


def load_memory(state: JarvisState):
    memories = memory.get_all()
    return {"memories": memories}


def process_request(state: JarvisState):
    intent = state["intent"]
    if intent == "more_images":
        show_more_images()
        answer = "Here are the next images."

    elif intent == "image_search":
        query = state["user_input"]
        show_images(query)
        answer = "Here are the images I found."

    elif intent == "memory":
        memories = state.get("memories", [])

        if memories:
            answer = "Here is what I remember:\n"

            for item in memories:
                answer += (
                    f"- [{item['category']}] "
                    f"{item['information']}\n"
                )
        else:
            answer = "I don't have any saved memories."

    else:
        answer = brain.generate_response(
            messages=state["messages"],
            memories=state.get("memories", [])
        )

    return {"response": answer}


builder = StateGraph(JarvisState)

builder.add_node("understand", understand_request)
builder.add_node("load_memory", load_memory)
builder.add_node("process", process_request)

builder.add_edge(START, "understand")
builder.add_edge("understand", "load_memory")
builder.add_edge("load_memory", "process")
builder.add_edge("process", END)

jarvis_graph = builder.compile()
