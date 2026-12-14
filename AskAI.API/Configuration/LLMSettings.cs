namespace AskAI.API.Configuration;

/// <summary>Bound from the "LLM" section of appsettings.json.</summary>
public class LLMSettings
{
    public const string SectionName = "LLM";

    /// <summary>Which AI provider to call: "Gemini" or "Anthropic".</summary>
    public string Provider { get; set; } = "Gemini";

    public int MaxTokens { get; set; } = 16000;

    public string SystemPrompt { get; set; } =
        "You are AskAI, a helpful, concise assistant. Answer clearly and use Markdown when it helps.";

    public GeminiSettings Gemini { get; set; } = new();

    public AnthropicSettings Anthropic { get; set; } = new();
}

public class GeminiSettings
{
    /// <summary>
    /// Set with `dotnet user-secrets set "LLM:Gemini:ApiKey" "..."` or the
    /// LLM__Gemini__ApiKey environment variable. Never commit a real key here.
    /// </summary>
    public string? ApiKey { get; set; }

    public string Model { get; set; } = "gemini-3.5-flash";

    public string BaseUrl { get; set; } = "https://generativelanguage.googleapis.com/v1beta/";
}

public class AnthropicSettings
{
    /// <summary>
    /// Optional. Leave empty to use the ANTHROPIC_API_KEY environment variable
    /// or a profile from `ant auth login`. Never commit a real key here.
    /// </summary>
    public string? ApiKey { get; set; }

    public string Model { get; set; } = "claude-opus-5-5";

    /// <summary>low | medium | high | xhigh | max</summary>
    public string Effort { get; set; } = "medium";
}
