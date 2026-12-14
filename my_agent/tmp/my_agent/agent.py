import os
from dotenv import load_dotenv
from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm

from datetime import datetime
from zoneinfo import ZoneInfo



load_dotenv()


def get_current_time(city: str) -> dict:
    """
    Get the current local time of a city.

    Args:
        city: City name provided by the user.
              Examples: Mumbai, Nagpur, London, New York.

    Instructions:
        - Accept city names, not timezone names.
        - Resolve the city's timezone internally.
        - Do not ask the user to provide a timezone.
        - If the city is ambiguous, ask the user to clarify.
        - Return the local date, time and timezone.

    Returns:
        Dictionary containing status, city, timezone,
        date and current local time.
    """
    try:
        now = datetime.now(ZoneInfo(city))
        
        data = {
            "status": "success",
            "city": city,
            "timezone": str(now.tzinfo),
            "time": now.strftime("%I:%M:%S %p"),
            "date": now.strftime("%Y-%m-%d"),
            "timezone": str(now.tzinfo)
        }
        return data

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }



def get_weather(city: str) -> dict:
    """Returns the current weather in a specified city."""
    return {"status": "success", "city": city, "weather": "Sunny, 25°C"}

root_agent = Agent(
    model=LiteLlm(
        model=os.getenv("OPENAI_MODEL"),
        api_key=os.getenv("OPENAI_API_KEY"),
    ),
    name='root_agent',
    description='A helpful assistant for user questions.',
    instruction=' You are a helpful assistant.  Use available tools whenever they are needed to answer questions requiring external or real-time information.  Never fabricate tool results.',
    tools=[get_current_time, get_weather]
)
