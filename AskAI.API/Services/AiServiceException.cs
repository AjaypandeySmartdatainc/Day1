namespace AskAI.API.Services;

/// <summary>
/// A failure from the AI provider, carrying the HTTP status to return to the UI
/// and a message that is safe to show to the user.
/// </summary>
public class AiServiceException(int statusCode, string userMessage, string? detail = null)
    : Exception(detail ?? userMessage)
{
    public int StatusCode { get; } = statusCode;
    public string UserMessage { get; } = userMessage;
}
