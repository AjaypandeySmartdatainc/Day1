using AskAI.API.Configuration;
using AskAI.API.Models;
using Anthropic;
using Anthropic.Models.Beta.Messages;
using Microsoft.Extensions.Options;

namespace AskAI.API.Services;

public class ChatService : IChatService
{
    private readonly AnthropicClient _client;
    private readonly LLMSettings _settings;

    public ChatService(AnthropicClient client, IOptions<LLMSettings> settings)
    {
        _client = client;
        _settings = settings.Value;
    }

    public async Task<ChatResponse> AskAsync(ChatRequest request, CancellationToken cancellationToken = default)
    {
        var messages = new List<BetaMessageParam>();
        foreach (var turn in request.History.Where(t => !string.IsNullOrWhiteSpace(t.Content)))
        {
            messages.Add(turn.Role == "assistant"
                ? new BetaAssistantMessageParam { Content = turn.Content }
                : new BetaUserMessageParam { Content = turn.Content });
        }
        messages.Add(new BetaUserMessageParam { Content = request.Message });

        var parameters = new MessageCreateParams
        {
            Model = _settings.Anthropic.Model,
            MaxTokens = _settings.MaxTokens,
            System = _settings.SystemPrompt,
            OutputConfig = new BetaOutputConfig { Effort = ParseEffort(_settings.Anthropic.Effort) },
            // If a safety classifier declines the request, let the API re-serve it
            // on its recommended fallback model instead of returning a refusal.
            Betas = ["server-side-fallback-2026-07-01"],
            Fallbacks = new Default(),
            Messages = messages,
        };

        BetaMessage response = await _client.Beta.Messages.Create(parameters, cancellationToken);

        string reply = response.StopReason == "refusal"
            ? "Sorry, I can't help with that request."
            : string.Join("\n", response.Content
                .Select(b => b.Value)
                .OfType<BetaTextBlock>()
                .Select(t => t.Text));

        return new ChatResponse
        {
            Reply = reply,
            Model = response.Model,
            StopReason = response.StopReason?.ToString(),
            InputTokens = response.Usage.InputTokens,
            OutputTokens = response.Usage.OutputTokens,
        };
    }

    private static Effort ParseEffort(string value) => value.ToLowerInvariant() switch
    {
        "low" => Effort.Low,
        "high" => Effort.High,
        "xhigh" => Effort.Xhigh,
        "max" => Effort.Max,
        _ => Effort.Medium,
    };
}
