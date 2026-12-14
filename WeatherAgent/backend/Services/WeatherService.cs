using System.ComponentModel;
using System.Globalization;
using System.Text.Json;
using WeatherAgent.Api.Models;

namespace WeatherAgent.Api.Services;

/// <summary>
/// Gets real weather data from Open-Meteo (free, no API key).
/// The public methods marked with [Description] are the agent's tools.
/// </summary>
public class WeatherService(IHttpClientFactory httpFactory, IConfiguration config)
{
    private readonly string _geoUrl = config["Weather:GeocodingUrl"]!;
    private readonly string _forecastUrl = config["Weather:ForecastUrl"]!;

    [Description("Get the current weather for a city.")]
    public async Task<CurrentWeather?> GetCurrentWeatherAsync(
        [Description("City name, e.g. 'Pune' or 'London'")] string city)
    {
        var place = await FindCityAsync(city);
        if (place is null) return null;

        var url = $"{_forecastUrl}?latitude={Inv(place.Value.Lat)}&longitude={Inv(place.Value.Lon)}" +
                  "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code";
        using var doc = await GetJsonAsync(url);
        var c = doc.RootElement.GetProperty("current");

        return new CurrentWeather(
            place.Value.Name,
            place.Value.Country,
            c.GetProperty("temperature_2m").GetDouble(),
            c.GetProperty("apparent_temperature").GetDouble(),
            c.GetProperty("relative_humidity_2m").GetInt32(),
            c.GetProperty("wind_speed_10m").GetDouble(),
            Describe(c.GetProperty("weather_code").GetInt32()),
            c.GetProperty("time").GetString()!);
    }

    [Description("Get the daily weather forecast for a city for the next few days.")]
    public async Task<WeatherForecast?> GetForecastAsync(
        [Description("City name, e.g. 'Mumbai'")] string city,
        [Description("Number of days (1-7)")] int days = 3)
    {
        var place = await FindCityAsync(city);
        if (place is null) return null;

        days = Math.Clamp(days, 1, 7);
        var url = $"{_forecastUrl}?latitude={Inv(place.Value.Lat)}&longitude={Inv(place.Value.Lon)}" +
                  "&daily=temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code" +
                  $"&timezone=auto&forecast_days={days}";
        using var doc = await GetJsonAsync(url);
        var d = doc.RootElement.GetProperty("daily");

        var list = new List<DailyForecast>();
        for (var i = 0; i < d.GetProperty("time").GetArrayLength(); i++)
        {
            list.Add(new DailyForecast(
                d.GetProperty("time")[i].GetString()!,
                d.GetProperty("temperature_2m_min")[i].GetDouble(),
                d.GetProperty("temperature_2m_max")[i].GetDouble(),
                d.GetProperty("precipitation_probability_max")[i].ValueKind == JsonValueKind.Number
                    ? d.GetProperty("precipitation_probability_max")[i].GetInt32() : 0,
                Describe(d.GetProperty("weather_code")[i].GetInt32())));
        }
        return new WeatherForecast(place.Value.Name, place.Value.Country, list);
    }

    private async Task<(string Name, string Country, double Lat, double Lon)?> FindCityAsync(string city)
    {
        using var doc = await GetJsonAsync($"{_geoUrl}?name={Uri.EscapeDataString(city)}&count=1");
        if (!doc.RootElement.TryGetProperty("results", out var results) || results.GetArrayLength() == 0)
            return null;

        var r = results[0];
        return (r.GetProperty("name").GetString()!,
                r.TryGetProperty("country", out var co) ? co.GetString()! : "",
                r.GetProperty("latitude").GetDouble(),
                r.GetProperty("longitude").GetDouble());
    }

    private async Task<JsonDocument> GetJsonAsync(string url)
    {
        var http = httpFactory.CreateClient();
        await using var stream = await http.GetStreamAsync(url);
        return await JsonDocument.ParseAsync(stream);
    }

    private static string Inv(double v) => v.ToString(CultureInfo.InvariantCulture);

    // WMO weather codes -> text
    private static string Describe(int code) => code switch
    {
        0 => "Clear sky",
        1 or 2 => "Partly cloudy",
        3 => "Overcast",
        45 or 48 => "Fog",
        51 or 53 or 55 => "Drizzle",
        61 or 63 or 65 => "Rain",
        66 or 67 => "Freezing rain",
        71 or 73 or 75 or 77 => "Snow",
        80 or 81 or 82 => "Rain showers",
        85 or 86 => "Snow showers",
        95 or 96 or 99 => "Thunderstorm",
        _ => "Unknown"
    };
}
