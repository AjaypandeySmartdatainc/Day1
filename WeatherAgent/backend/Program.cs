using WeatherAgent.Api.Models;
using WeatherAgent.Api.Services;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddHttpClient();
builder.Services.AddSingleton<WeatherService>();
builder.Services.AddSingleton<WeatherAgentService>();

var origins = builder.Configuration.GetSection("Cors:AllowedOrigins").Get<string[]>() ?? [];
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p.WithOrigins(origins).AllowAnyHeader().AllowAnyMethod()));

var app = builder.Build();
app.UseCors();

// Chat with the agent
app.MapPost("/api/chat", async (AgentChatRequest req, WeatherAgentService agent, CancellationToken ct) =>
{
    if (string.IsNullOrWhiteSpace(req.Message)) return Results.BadRequest("Message is required.");
    try
    {
        return Results.Ok(await agent.ChatAsync(req, ct));
    }
    catch (Exception ex)
    {
        return Results.Problem($"Agent error: {ex.Message}");
    }
});

// Direct weather lookup (no agent) - handy for testing the tool
app.MapGet("/api/weather/{city}", async (string city, WeatherService weather) =>
    await weather.GetCurrentWeatherAsync(city) is { } w ? Results.Ok(w) : Results.NotFound($"City '{city}' not found."));

app.MapGet("/", () => "Weather Agent API is running. POST /api/chat  |  GET /api/weather/{city}");

app.Run();
