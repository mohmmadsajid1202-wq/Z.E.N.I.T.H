import os
from dotenv import load_dotenv
from groq import Groq
from memory_extractor import extract_memories


def run_manual_test():
    load_dotenv()
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))

    message = """
I am Sajid. I am a BCA student.
I am learning Python and LangGraph.
I am building a personal AI assistant called Z.E.N.I.T.H.
My long-term goal is to become an AI developer.
"""

    memories = extract_memories(client, message)
    print("\nExtracted memories:\n")
    for index, memory in enumerate(memories, start=1):
        print(f"{index}. [{memory['category']}]")
        print(memory["information"])
        print()


if __name__ == "__main__":
    run_manual_test()
