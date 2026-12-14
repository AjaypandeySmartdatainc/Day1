using System.ComponentModel.DataAnnotations;

namespace AskAI.API.Models;

public class ChatRequest
{
    /// <summary>The new user message.</summary>
    [Required, MinLength(1)]
    public string Message { get; set; } = string.Empty;

    /// <summary>Earlier turns of the conversation, oldest first.</summary>
    public List<ChatTurn> History { get; set; } = [];
}

public class ChatTurn
{
    /// <summary>"user" or "assistant".</summary>
    [Required]
    public string Role { get; set; } = "user";

    [Required]
    public string Content { get; set; } = string.Empty;
}
