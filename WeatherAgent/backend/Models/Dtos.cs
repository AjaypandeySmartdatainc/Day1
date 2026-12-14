namespace WeatherAgent.Api.Models;

public record AgentChatRequest(string Message, string? SessionId);

public record AgentChatResponse(string Reply, string SessionId, string Mode);

public record CurrentWeather(
    string Location,
    string Country,
    double TemperatureC,
    double FeelsLikeC,
    int HumidityPercent,
    double WindKmh,
    string Condition,
    string Time);

public record DailyForecast(
    string Date,
    double MinC,
    double MaxC,
    int RainChancePercent,
    string Condition);

public record WeatherForecast(string Location, string Country, List<DailyForecast> Days);
