import os
from dotenv import load_dotenv

from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm
from google.genai import types

from datetime import datetime
from zoneinfo import ZoneInfo

load_dotenv()

root_agent = Agent(
    model=LiteLlm(
        model=os.getenv("OPENAI_MODEL"),
        api_key=os.getenv("OPENAI_API_KEY"),
    ),
    name='root_agent',
    description='A helpful assistant for user questions.',
    instruction=' You are a helpful assistant.  Use available tools whenever they are needed to answer questions requiring external or real-time information.  Never fabricate tool results.',
    tools=[get_current_time, get_weather],
    llm_config=types.GenerateContentConfig(
        temperature=0.2,
        max_output_tokens=12,
        top_p=0.8,
        top_k=40
    )
)


def get_current_time(timezone: str) -> dict:
    """
    Get current time for a location.

    Arguments:get_current_time(timezone="Asia/Kolkata")

    Convert the user's city into an IANA timezone.
    Examples:
    Mumbai -> Asia/Kolkata
    Nagpur -> Asia/Kolkata
    London -> Europe/London
    Tokyo -> Asia/Tokyo

    Pass the timezone, NOT the city name.
    """
    try:
        now = datetime.now(ZoneInfo(timezone))
        
        data = {
            "status": "success",
            "timezone": timezone,
            "time": now.strftime("%I:%M:%S %p"),
            "date": now.strftime("%Y-%m-%d")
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


