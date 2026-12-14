using System.ClientModel;
using System.Collections.Concurrent;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using OpenAI;
using OpenAI.Chat;
using WeatherAgent.Api.Models;

namespace WeatherAgent.Api.Services;

/// <summary>
/// The weather agent, built with the Microsoft Agent Framework.
///  - "agent" mode: the LLM decides when to call the weather tools (needs Agent:ApiKey).
///  - "demo" mode: no API key set, so a simple rule-based fallback calls the tools directly.
/// Conversations are kept in memory (no database).
/// </summary>
public class WeatherAgentService
{
    private readonly WeatherService _weather;
    private readonly AIAgent? _agent;
    private readonly ConcurrentDictionary<string, AgentSession> _sessions = new();

    public WeatherAgentService(WeatherService weather, IConfiguration config)
    {
        _weather = weather;

        var apiKey = config["Agent:ApiKey"];
        if (string.IsNullOrWhiteSpace(apiKey)) return; // demo mode

        var options = new OpenAIClientOptions();
        var endpoint = config["Agent:Endpoint"];
        if (!string.IsNullOrWhiteSpace(endpoint)) options.Endpoint = new Uri(endpoint); // e.g. Ollama / Azure / any OpenAI-compatible API

        var chatClient = new ChatClient(config["Agent:Model"], new ApiKeyCredential(apiKey), options);

        _agent = chatClient.AsAIAgent(
            instructions: config["Agent:Instructions"],
            name: "WeatherAgent",
            description: "Answers questions about current weather and forecasts.",
            tools:
            [
                AIFunctionFactory.Create(_weather.GetCurrentWeatherAsync),
                AIFunctionFactory.Create(_weather.GetForecastAsync)
            ]);
    }

    public async Task<AgentChatResponse> ChatAsync(AgentChatRequest request, CancellationToken ct)
    {
        var sessionId = string.IsNullOrWhiteSpace(request.SessionId) ? Guid.NewGuid().ToString("N") : request.SessionId;

        if (_agent is null)
            return new AgentChatResponse(await DemoReplyAsync(request.Message), sessionId, "demo");

        if (!_sessions.TryGetValue(sessionId, out var session))
        {
            session = await _agent.CreateSessionAsync(ct);
            _sessions[sessionId] = session;
        }

        var result = await _agent.RunAsync(request.Message, session, cancellationToken: ct);
        return new AgentChatResponse(result.Text, sessionId, "agent");
    }

    // ---------- Demo mode (no LLM) ----------
    private async Task<string> DemoReplyAsync(string message)
    {
        var city = ExtractCity(message);
        if (city is null)
            return "Tell me a city, e.g. \"Weather in Pune\" or \"Forecast for London\".";

        var wantsForecast = Regex.IsMatch(message, @"forecast|tomorrow|week|days|next", RegexOptions.IgnoreCase);

        if (wantsForecast)
        {
            var f = await _weather.GetForecastAsync(city, 3);
            if (f is null) return $"Sorry, I couldn't find \"{city}\".";
            var sb = new StringBuilder($"3-day forecast for {f.Location}, {f.Country}:");
            foreach (var d in f.Days)
                sb.Append($"\n• {d.Date}: {d.Condition}, {d.MinC:0}°C – {d.MaxC:0}°C, rain {d.RainChancePercent}%");
            return sb.ToString();
        }

        var w = await _weather.GetCurrentWeatherAsync(city);
        if (w is null) return $"Sorry, I couldn't find \"{city}\".";
        return $"Right now in {w.Location}, {w.Country}: {w.Condition}, {w.TemperatureC:0}°C " +
               $"(feels like {w.FeelsLikeC:0}°C), humidity {w.HumidityPercent}%, wind {w.WindKmh:0} km/h.";
    }

    private static string? ExtractCity(string message)
    {
        var m = Regex.Match(message, @"\b(?:in|for|at|of)\s+([A-Za-z\s\.\-']+?)(?:\?|\.|,|!|$|\s+(?:today|tomorrow|now|this|next))",
            RegexOptions.IgnoreCase);
        if (m.Success) return m.Groups[1].Value.Trim();

        // Single word / short message like "Pune" or "New York"
        var trimmed = message.Trim().TrimEnd('?', '.', '!');
        return Regex.IsMatch(trimmed, @"^[A-Za-z\s\.\-']{2,40}$") && trimmed.Split(' ').Length <= 3 ? trimmed : null;
    }
}
