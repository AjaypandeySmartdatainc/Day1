import os
from dotenv import load_dotenv
from google import genai
from tools import check_doctor_availability

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)

chat = client.chats.create(
    model="gemini-3.5-flash-lite",
    config={
        "tools": [check_doctor_availability],
        "system_instruction": """
        You are a helpful clinic appointment assistant.

        Your responsibilities:
        1. Understand patient requests.
        2. Ask for missing information.
        3. Check doctor availability using the available tool.
        4. Provide clear responses.
        5. Never invent doctor availability.
        """
    }
)

print("Clinic Agent Started! Type 'exit' to quit.\n")

while True:
    user_input = input("You: ")

    if user_input.lower() == "exit":
        print("Agent: Goodbye!")
        break

    response = chat.send_message(user_input)

    print("\nAgent:", response.text, "\n")