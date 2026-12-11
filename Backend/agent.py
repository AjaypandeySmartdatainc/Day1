"""
agent.py  🧠
------------
The LangGraph agent. This is the "brain" of our system.

How it works (the graph):

            ┌──────────┐
  START ──► │  router  │  LLM decides: flower / clinic / general
            └────┬─────┘
       ┌─────────┼──────────────┐
       ▼         ▼              ▼
  flower_agent  clinic_agent  general_agent ──► END
     │  ▲          │  ▲
     ▼  │          ▼  │
  flower_tools   clinic_tools        (agent calls tools, reads the result,
     │              │                  and repeats until the job is done)
     ▼              ▼
    END            END
"""

import os
from datetime import date
from typing import Literal

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, Field

from clinic_tools import clinic_tools
from flower_tools import flower_tools

# ============================================================
# 1. LLM SETUP (OpenAI)
# ============================================================
load_dotenv()  # reads OPENAI_API_KEY from the .env file

if not os.getenv("OPENAI_API_KEY"):
    raise RuntimeError("OPENAI_API_KEY is missing. Copy .env.example to .env and put your key in it.")

llm = ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)


# ============================================================
# 2. STATE  (the data that moves through the graph)
# ============================================================
class AgentState(MessagesState):
    # MessagesState already gives us:  messages -> the full chat history
    industry: str  # router's decision: "flower", "clinic" or "general"


# ============================================================
# 3. PROMPTS  (instructions for each agent)
# ============================================================
ROUTER_PROMPT = """You are a router for a company that works in two industries:
1. flower -> flower shop: flower stock, prices, placing / tracking / cancelling flower orders.
2. clinic -> medical clinic: doctors, availability, booking / checking / cancelling appointments, health visits.

Read the conversation and decide which industry the user's LATEST message is about.
Short follow-up answers (like a name, a date or an address) belong to the same industry
as the assistant's previous question.
Greetings or anything unrelated -> general."""

FLOWER_PROMPT = """You are the Flower Shop assistant.
You help customers check flower stock, place orders, track orders and cancel orders.
Rules:
- Always use your tools. Never invent stock, prices or order IDs.
- To place an order you need: customer name, flower name, quantity and delivery address.
  If anything is missing, ask the user for it before placing the order.
- After a tool runs, clearly tell the user what was done (include the order ID).
- Reply in short, friendly plain text (no markdown)."""

CLINIC_PROMPT = """You are the Clinic assistant.
You help patients check doctor availability, book, check and cancel appointments.
Today's date is {today}. Convert words like "tomorrow" into YYYY-MM-DD dates.
Rules:
- Always use your tools. Never invent time slots or appointment IDs.
- To book you need: patient name, type of doctor, date and time.
  If anything is missing, ask the user for it before booking.
- After a tool runs, clearly tell the user what was done (include the appointment ID).
- Reply in short, friendly plain text (no markdown)."""

GENERAL_PROMPT = """You are the front-desk assistant of a company that has a Flower Shop and a Clinic.
Greet the user and tell them you can help with:
- Flower shop: check stock, place / track / cancel flower orders.
- Clinic: check doctor availability, book / check / cancel appointments.
For unrelated questions, politely say you can only help with flowers and clinic work.
Reply in short, friendly plain text (no markdown)."""


# ============================================================
# 4. NODES  (each node is a normal Python function)
# ============================================================
class RouteDecision(BaseModel):
    """The router LLM must answer in exactly this format."""
    industry: Literal["flower", "clinic", "general"] = Field(description="Which industry the user needs")
    reason: str = Field(description="One short sentence explaining the decision")


def router_node(state: AgentState):
    """Look at the conversation and decide: flower, clinic or general."""
    # Give the router the last few user/assistant text messages as plain text
    lines = []
    for msg in state["messages"]:
        if isinstance(msg, HumanMessage):
            lines.append(f"User: {msg.content}")
        elif isinstance(msg, AIMessage) and msg.content:
            lines.append(f"Assistant: {msg.content}")
    conversation = "\n".join(lines[-6:])

    router_llm = llm.with_structured_output(RouteDecision)
    decision = router_llm.invoke([SystemMessage(ROUTER_PROMPT), HumanMessage(conversation)])

    print(f"\n🧭 ROUTER decided: {decision.industry.upper()}  (reason: {decision.reason})")
    return {"industry": decision.industry}


def flower_agent(state: AgentState):
    """Flower agent: the LLM can call ONLY flower tools."""
    print("🌸 FLOWER AGENT is thinking...")
    flower_llm = llm.bind_tools(flower_tools)
    response = flower_llm.invoke([SystemMessage(FLOWER_PROMPT)] + state["messages"])
    return {"messages": [response]}


def clinic_agent(state: AgentState):
    """Clinic agent: the LLM can call ONLY clinic tools."""
    print("🏥 CLINIC AGENT is thinking...")
    clinic_llm = llm.bind_tools(clinic_tools)
    prompt = CLINIC_PROMPT.format(today=date.today().isoformat())
    response = clinic_llm.invoke([SystemMessage(prompt)] + state["messages"])
    return {"messages": [response]}


def general_agent(state: AgentState):
    """General agent: greetings and unrelated questions. No tools."""
    print("💬 GENERAL AGENT is replying...")
    response = llm.invoke([SystemMessage(GENERAL_PROMPT)] + state["messages"])
    return {"messages": [response]}


def pick_agent(state: AgentState) -> str:
    """Used after the router: returns the name of the next node."""
    return state["industry"]


# ============================================================
# 5. BUILD THE GRAPH
# ============================================================
graph = StateGraph(AgentState)

# add all nodes
graph.add_node("router", router_node)
graph.add_node("flower_agent", flower_agent)
graph.add_node("flower_tools", ToolNode(flower_tools))   # ToolNode runs the tool the LLM asked for
graph.add_node("clinic_agent", clinic_agent)
graph.add_node("clinic_tools", ToolNode(clinic_tools))
graph.add_node("general_agent", general_agent)

# every message starts at the router
graph.add_edge(START, "router")

# router -> one of the three agents
graph.add_conditional_edges(
    "router",
    pick_agent,
    {"flower": "flower_agent", "clinic": "clinic_agent", "general": "general_agent"},
)

# tools_condition: if the LLM asked for a tool -> go to "tools", otherwise -> END
graph.add_conditional_edges("flower_agent", tools_condition, {"tools": "flower_tools", END: END})
graph.add_edge("flower_tools", "flower_agent")  # after the tool runs, go back to the agent

graph.add_conditional_edges("clinic_agent", tools_condition, {"tools": "clinic_tools", END: END})
graph.add_edge("clinic_tools", "clinic_agent")

graph.add_edge("general_agent", END)

# MemorySaver = the agent remembers each chat session (by session_id) while the server runs
agent = graph.compile(checkpointer=MemorySaver())


# ============================================================
# 6. HELPER USED BY THE API
# ============================================================
def run_agent(user_message: str, session_id: str) -> dict:
    """Send one user message to the agent and return its reply + the actions it did."""
    config = {"configurable": {"thread_id": session_id}}
    result = agent.invoke({"messages": [HumanMessage(user_message)]}, config=config)

    # Only look at the messages created in THIS turn (after the user's latest message)
    all_messages = result["messages"]
    last_user_index = max(i for i, m in enumerate(all_messages) if isinstance(m, HumanMessage))
    new_messages = all_messages[last_user_index + 1:]

    # Collect every tool the agent called: name, arguments and result
    actions = {}
    for msg in new_messages:
        if isinstance(msg, AIMessage):
            for call in msg.tool_calls:
                actions[call["id"]] = {"tool": call["name"], "args": call["args"], "result": ""}
        elif isinstance(msg, ToolMessage) and msg.tool_call_id in actions:
            actions[msg.tool_call_id]["result"] = msg.content

    return {
        "industry": result["industry"],
        "reply": all_messages[-1].content,
        "actions": list(actions.values()),
    }
