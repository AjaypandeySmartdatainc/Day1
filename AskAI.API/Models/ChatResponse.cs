namespace AskAI.API.Models;

public class ChatResponse
{
    public string Reply { get; set; } = string.Empty;
    public string Model { get; set; } = string.Empty;
    public string? StopReason { get; set; }
    public long InputTokens { get; set; }
    public long OutputTokens { get; set; }
}
