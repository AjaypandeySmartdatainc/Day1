using System.Net;
using System.Net.Http.Json;
using System.Text.Json.Nodes;
using AskAI.API.Configuration;
using AskAI.API.Models;
using Microsoft.Extensions.Options;

namespace AskAI.API.Services;

/// <summary>Calls the Gemini API (generateContent) over REST.</summary>
public class GeminiChatService : IChatService
{
    private const int MaxAttempts = 3;

    private readonly HttpClient _http;
    private readonly LLMSettings _settings;
    private readonly ILogger<GeminiChatService> _logger;

    public GeminiChatService(HttpClient http, IOptions<LLMSettings> settings, ILogger<GeminiChatService> logger)
    {
        _http = http;
        _settings = settings.Value;
        _logger = logger;
    }

    public async Task<ChatResponse> AskAsync(ChatRequest request, CancellationToken cancellationToken = default)
    {
        var gemini = _settings.Gemini;
        if (string.IsNullOrWhiteSpace(gemini.ApiKey))
        {
            throw new AiServiceException(StatusCodes.Status500InternalServerError,
                "The AI service is not configured. Set the Gemini API key on the server.");
        }

        var contents = new JsonArray();
        foreach (var turn in request.History.Where(t => !string.IsNullOrWhiteSpace(t.Content)))
        {
            contents.Add(Content(turn.Role == "assistant" ? "model" : "user", turn.Content));
        }
        contents.Add(Content("user", request.Message));

        var body = new JsonObject
        {
            ["systemInstruction"] = new JsonObject { ["parts"] = new JsonArray(new JsonObject { ["text"] = _settings.SystemPrompt }) },
            ["contents"] = contents,
            ["generationConfig"] = new JsonObject { ["maxOutputTokens"] = _settings.MaxTokens },
        };

        JsonNode json = await SendWithRetryAsync($"models/{gemini.Model}:generateContent", body, gemini.ApiKey, cancellationToken);

        var candidate = json["candidates"]?[0];
        string? finishReason = candidate?["finishReason"]?.GetValue<string>();

        string reply = string.Join("", (candidate?["content"]?["parts"]?.AsArray() ?? [])
            .Where(p => p?["thought"]?.GetValue<bool>() != true)
            .Select(p => p?["text"]?.GetValue<string>() ?? ""));

        if (string.IsNullOrWhiteSpace(reply))
        {
            string? blockReason = json["promptFeedback"]?["blockReason"]?.GetValue<string>();
            reply = blockReason != null || finishReason is "SAFETY" or "PROHIBITED_CONTENT" or "BLOCKLIST"
                ? "Sorry, I can't help with that request."
                : "Sorry, I couldn't generate a response. Please try again.";
        }

        var usage = json["usageMetadata"];
        return new ChatResponse
        {
            Reply = reply,
            Model = json["modelVersion"]?.GetValue<string>() ?? gemini.Model,
            StopReason = finishReason,
            InputTokens = usage?["promptTokenCount"]?.GetValue<long>() ?? 0,
            OutputTokens = usage?["candidatesTokenCount"]?.GetValue<long>() ?? 0,
        };
    }

    private async Task<JsonNode> SendWithRetryAsync(string path, JsonObject body, string apiKey, CancellationToken cancellationToken)
    {
        for (int attempt = 1; ; attempt++)
        {
            using var message = new HttpRequestMessage(HttpMethod.Post, path) { Content = JsonContent.Create(body) };
            message.Headers.Add("x-goog-api-key", apiKey);

            HttpResponseMessage response;
            try
            {
                response = await _http.SendAsync(message, cancellationToken);
            }
            catch (HttpRequestException ex)
            {
                throw new AiServiceException(StatusCodes.Status502BadGateway,
                    "Could not reach the AI service. Check the server's internet connection.", ex.Message);
            }
            catch (TaskCanceledException ex) when (!cancellationToken.IsCancellationRequested)
            {
                throw new AiServiceException(StatusCodes.Status504GatewayTimeout,
                    "The AI service took too long to respond. Please try again.", ex.Message);
            }

            using (response)
            {
                string text = await response.Content.ReadAsStringAsync(cancellationToken);
                if (response.IsSuccessStatusCode)
                {
                    return JsonNode.Parse(text) ?? new JsonObject();
                }

                bool transient = response.StatusCode is HttpStatusCode.ServiceUnavailable
                    or HttpStatusCode.TooManyRequests or HttpStatusCode.InternalServerError;
                _logger.LogWarning("Gemini returned {Status} (attempt {Attempt}): {Body}", (int)response.StatusCode, attempt, text);

                if (transient && attempt < MaxAttempts)
                {
                    await Task.Delay(TimeSpan.FromSeconds(attempt * 1.5), cancellationToken);
                    continue;
                }

                throw ToException(response.StatusCode, text);
            }
        }
    }

    private static AiServiceException ToException(HttpStatusCode status, string body)
    {
        string? apiMessage = null;
        try { apiMessage = JsonNode.Parse(body)?["error"]?["message"]?.GetValue<string>(); } catch { }

        return status switch
        {
            HttpStatusCode.BadRequest when apiMessage?.Contains("API key", StringComparison.OrdinalIgnoreCase) == true =>
                new(StatusCodes.Status500InternalServerError, "The server's AI API key is invalid.", apiMessage),
            HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden =>
                new(StatusCodes.Status500InternalServerError, "The server's AI API key was rejected. Check that it is valid and enabled.", apiMessage),
            HttpStatusCode.NotFound =>
                new(StatusCodes.Status500InternalServerError, "The configured AI model is not available. Update LLM:Gemini:Model on the server.", apiMessage),
            HttpStatusCode.TooManyRequests =>
                new(StatusCodes.Status429TooManyRequests, "You've hit the AI usage limit. Please wait a moment and try again.", apiMessage),
            HttpStatusCode.ServiceUnavailable or HttpStatusCode.InternalServerError =>
                new(StatusCodes.Status503ServiceUnavailable, "The AI model is busy right now. Please try again in a few seconds.", apiMessage),
            HttpStatusCode.BadRequest =>
                new(StatusCodes.Status400BadRequest, "The AI service couldn't process that message. Try rephrasing or shortening it.", apiMessage),
            _ => new(StatusCodes.Status502BadGateway, "The AI service returned an unexpected error. Please try again.", apiMessage),
        };
    }

    private static JsonObject Content(string role, string text) => new()
    {
        ["role"] = role,
        ["parts"] = new JsonArray(new JsonObject { ["text"] = text }),
    };
}
