# 🌦️ Weather Agent (Angular + .NET + Microsoft Agent Framework)

A small agentic example: you ask about the weather in plain English, and an AI agent decides
which **tool** to call (current weather or forecast), fetches real data, and answers.

```
Angular chat UI  ──►  .NET API /api/chat  ──►  AIAgent (Microsoft Agent Framework)
 (localhost:4200)      (localhost:5044)          │  decides which tool to call
                                                 ├─ GetCurrentWeatherAsync(city)
                                                 └─ GetForecastAsync(city, days)
                                                        │
                                                        ▼
                                              Open-Meteo API (free, no key)
```

* No database: chat sessions live in memory.
* No weather API key needed: [Open-Meteo](https://open-meteo.com) is free.
* Works **without** an LLM key too, in "demo mode" (a simple rule-based fallback).

## Folder structure

```
WeatherAgent/
├── backend/                         .NET 9 Web API
│   ├── appsettings.json             ⚙️  all configuration (LLM key, model, URLs, CORS)
│   ├── Program.cs                   endpoints + DI + CORS
│   ├── Models/Dtos.cs
│   └── Services/
│       ├── WeatherService.cs        the agent's tools (Open-Meteo calls)
│       └── WeatherAgentService.cs   the AI agent (Microsoft Agent Framework)
└── frontend/                        Angular 15 (standalone components)
    └── src/
        ├── environments/environment.ts   ⚙️  backend URL
        └── app/                          chat UI + API service
```

## Prerequisites

* .NET SDK 9
* Node.js 14.20+ (Angular 15 is the newest version that supports Node 14)

## Run it

**1. Backend** (terminal 1)

```powershell
cd D:\Agentic-Session\WeatherAgent\backend
dotnet run --launch-profile http
```

The API runs at http://localhost:5044. Quick checks:

* http://localhost:5044/api/weather/Pune (calls the tool directly)
* `POST http://localhost:5044/api/chat` with body `{ "message": "Weather in Pune?" }`

**2. Frontend** (terminal 2)

```powershell
cd D:\Agentic-Session\WeatherAgent\frontend
npm install        # first time only
npm start          # opens http://localhost:4200
```

## Turn on the real AI agent

Edit `backend/appsettings.json` (or use `dotnet user-secrets` so the key stays out of the file):

```json
"Agent": {
  "ApiKey": "sk-...your OpenAI key...",
  "Model": "gpt-4o-mini",
  "Endpoint": ""
}
```

| Provider | ApiKey | Model | Endpoint |
|---|---|---|---|
| OpenAI | your key | `gpt-4o-mini` | *(empty)* |
| Ollama (local, free) | `ollama` (any text) | `llama3.1` | `http://localhost:11434/v1` |
| Any OpenAI-compatible API | its key | its model | its `/v1` URL |

Restart the backend. The badge in the UI changes from **Demo mode** to **AI agent**.
In agent mode the agent remembers the conversation, so a follow-up like
"and tomorrow?" works.

## How the agent works (the important part)

```csharp
var agent = chatClient.AsAIAgent(
    instructions: "You are a friendly weather assistant...",
    name: "WeatherAgent",
    tools: [
        AIFunctionFactory.Create(weather.GetCurrentWeatherAsync),
        AIFunctionFactory.Create(weather.GetForecastAsync)
    ]);

var session = await agent.CreateSessionAsync();      // conversation memory
var result  = await agent.RunAsync("Umbrella in Mumbai tomorrow?", session);
```

The `[Description]` attributes on the tool methods tell the LLM what each tool does.
The framework handles the tool-calling loop for you.

## Same idea in other agent frameworks

| Framework | Language | Docs |
|---|---|---|
| Microsoft Agent Framework *(used here)* | C# / Python | https://learn.microsoft.com/en-us/agent-framework/overview/ |
| OpenAI Agents SDK | Python | https://openai.github.io/openai-agents-python/ |
| Google ADK | Python / Java | https://adk.dev |
| Strands Agents | Python | https://strandsagents.com |

In each one you define **tools** (functions), give the agent **instructions**, and **run** it.
