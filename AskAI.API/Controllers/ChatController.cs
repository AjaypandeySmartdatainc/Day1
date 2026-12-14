using AskAI.API.Models;
using AskAI.API.Services;
using Anthropic.Exceptions;
using Microsoft.AspNetCore.Mvc;

namespace AskAI.API.Controllers;

[ApiController]
[Route("api/[controller]")]
public class ChatController : ControllerBase
{
    private readonly IChatService _chatService;
    private readonly ILogger<ChatController> _logger;

    public ChatController(IChatService chatService, ILogger<ChatController> logger)
    {
        _chatService = chatService;
        _logger = logger;
    }

    /// <summary>POST /api/chat — send a message (plus history) and get Claude's reply.</summary>
    [HttpPost]
    public async Task<ActionResult<ChatResponse>> Post([FromBody] ChatRequest request, CancellationToken cancellationToken)
    {
        try
        {
            return Ok(await _chatService.AskAsync(request, cancellationToken));
        }
        catch (AiServiceException ex)
        {
            _logger.LogError(ex, "AI service error ({Status})", ex.StatusCode);
            return StatusCode(ex.StatusCode, new { error = ex.UserMessage });
        }
        catch (AnthropicRateLimitException ex)
        {
            _logger.LogWarning(ex, "Rate limited by the Claude API");
            return StatusCode(StatusCodes.Status429TooManyRequests, new { error = "The AI service is busy. Please try again shortly." });
        }
        catch (AnthropicApiException ex)
        {
            _logger.LogError(ex, "Claude API error");
            return StatusCode(StatusCodes.Status502BadGateway, new { error = "The AI service returned an error." });
        }
    }

    /// <summary>GET /api/chat/health — simple liveness check.</summary>
    [HttpGet("health")]
    public IActionResult Health() => Ok(new { status = "ok" });
}
