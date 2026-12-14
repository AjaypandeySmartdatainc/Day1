using AskAI.API.Configuration;
using AskAI.API.Services;
using Anthropic;
using Microsoft.Extensions.Options;

var builder = WebApplication.CreateBuilder(args);

var llmSection = builder.Configuration.GetSection(LLMSettings.SectionName);
builder.Services.Configure<LLMSettings>(llmSection);
var provider = llmSection.GetValue<string>(nameof(LLMSettings.Provider)) ?? "Gemini";

if (provider.Equals("Anthropic", StringComparison.OrdinalIgnoreCase))
{
    // One shared client. With no ApiKey configured it falls back to ANTHROPIC_API_KEY
    // or the profile created by `ant auth login`.
    builder.Services.AddSingleton(sp =>
    {
        var settings = sp.GetRequiredService<IOptions<LLMSettings>>().Value.Anthropic;
        return string.IsNullOrWhiteSpace(settings.ApiKey)
            ? new AnthropicClient()
            : new AnthropicClient { ApiKey = settings.ApiKey };
    });
    builder.Services.AddScoped<IChatService, ChatService>();
}
else
{
    builder.Services.AddHttpClient<IChatService, GeminiChatService>((sp, http) =>
    {
        var settings = sp.GetRequiredService<IOptions<LLMSettings>>().Value.Gemini;
        http.BaseAddress = new Uri(settings.BaseUrl);
        http.Timeout = TimeSpan.FromMinutes(3);
    });
}

builder.Services.AddControllers();

const string UiCorsPolicy = "AskAI.UI";
builder.Services.AddCors(options =>
    options.AddPolicy(UiCorsPolicy, policy => policy
        .WithOrigins(builder.Configuration.GetSection("Cors:AllowedOrigins").Get<string[]>() ?? ["http://localhost:4200"])
        .AllowAnyHeader()
        .AllowAnyMethod()));

var app = builder.Build();

app.UseCors(UiCorsPolicy);
app.MapControllers();

app.Run();
