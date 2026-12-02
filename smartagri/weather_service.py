import json
import math
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS = 8

WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherLocationNotFound(Exception):
    pass


class WeatherProviderError(Exception):
    pass


def build_weather_alerts(current, today, hourly_forecast):
    alerts = []
    temperature = current["temperature"]
    rain_probability = today["precipitation_probability_max"]
    rain_sum = today["precipitation_sum"]
    condition = current["condition"].casefold()

    if temperature >= 40:
        alerts.append({
            "level": "danger",
            "title": "High-temperature advisory",
            "message": "Avoid prolonged field exposure around midday and check stored water and livestock.",
        })
    elif temperature >= 35:
        alerts.append({
            "level": "warning",
            "title": "Heat advisory",
            "message": "Schedule strenuous farm work for cooler hours and provide adequate water.",
        })
    if "thunderstorm" in condition:
        alerts.append({
            "level": "danger",
            "title": "Thunderstorm advisory",
            "message": "Stay away from open fields and metal equipment until the provider reports safer conditions.",
        })
    if rain_probability >= 70 or rain_sum >= 10:
        alerts.append({
            "level": "warning",
            "title": "Heavy-rain or rain-plan advisory",
            "message": "Review irrigation, drainage and field-access plans; postpone spraying if rain is likely.",
        })
    if current["wind_speed"] >= 40:
        alerts.append({
            "level": "warning",
            "title": "Strong-wind advisory",
            "message": "Secure light structures and avoid spraying or exposed field work.",
        })
    if rain_probability < 20 and rain_sum < 1:
        alerts.append({
            "level": "watch",
            "title": "Low-rain watch",
            "message": "Today's provider forecast shows little rain; verify soil moisture before irrigation decisions.",
        })
    if not alerts:
        alerts.append({
            "level": "watch",
            "title": "Normal operating watch",
            "message": "No threshold-based weather alert was triggered. Continue routine farm checks.",
        })
    return alerts


def _fetch_json(url, parameters):
    request_url = f"{url}?{urlencode(parameters)}"
    request = Request(
        request_url,
        headers={"Accept": "application/json", "User-Agent": "SmartAgri/1.0"},
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise WeatherProviderError(
            f"Open-Meteo returned HTTP {error.code}."
        ) from None
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise WeatherProviderError(
            "Open-Meteo could not be reached or returned invalid data."
        ) from None
    if not isinstance(payload, dict):
        raise WeatherProviderError("Open-Meteo returned an unexpected response.")
    return payload


def _number(mapping, key):
    value = mapping.get(key)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise WeatherProviderError("Open-Meteo returned incomplete weather data.")
    return value


def get_current_weather(location_query):
    query = location_query.strip()
    if len(query) < 2 or len(query) > 100:
        raise WeatherLocationNotFound(
            "Enter a Karnataka town or district name between 2 and 100 characters."
        )

    geocoding = _fetch_json(
        GEOCODING_URL,
        {
            "name": f"{query}, Karnataka",
            "count": 10,
            "language": "en",
            "format": "json",
            "countryCode": "IN",
        },
    )
    matches = geocoding.get("results", [])
    if not isinstance(matches, list):
        raise WeatherProviderError("Open-Meteo returned invalid location data.")
    location = next(
        (
            match
            for match in matches
            if isinstance(match, dict)
            and str(match.get("country_code", "")).casefold() == "in"
            and str(match.get("admin1", "")).casefold() == "karnataka"
        ),
        None,
    )
    if location is None:
        raise WeatherLocationNotFound(
            "No matching location in Karnataka was found."
        )

    forecast = _fetch_json(
        FORECAST_URL,
        {
            "latitude": location.get("latitude"),
            "longitude": location.get("longitude"),
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,"
                "is_day,precipitation,weather_code,wind_speed_10m,"
                "wind_direction_10m"
            ),
            "daily": (
                "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                "precipitation_probability_max"
            ),
            "hourly": (
                "temperature_2m,precipitation_probability,precipitation,"
                "weather_code"
            ),
            "forecast_days": 2,
            "timezone": "auto",
        },
    )
    current = forecast.get("current")
    current_units = forecast.get("current_units")
    daily = forecast.get("daily")
    daily_units = forecast.get("daily_units")
    hourly = forecast.get("hourly")
    hourly_units = forecast.get("hourly_units")
    if not all(
        isinstance(value, dict)
        for value in (
            current,
            current_units,
            daily,
            daily_units,
            hourly,
            hourly_units,
        )
    ):
        raise WeatherProviderError("Open-Meteo returned incomplete weather data.")

    required_current = (
        "temperature_2m",
        "relative_humidity_2m",
        "apparent_temperature",
        "is_day",
        "precipitation",
        "weather_code",
        "wind_speed_10m",
        "wind_direction_10m",
    )
    for key in required_current:
        if key not in current or key not in current_units:
            raise WeatherProviderError("Open-Meteo returned incomplete weather data.")
    daily_keys = (
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_sum",
        "precipitation_probability_max",
    )
    if "time" not in daily or not isinstance(daily["time"], list) or not daily["time"]:
        raise WeatherProviderError("Open-Meteo returned incomplete daily data.")
    if any(
        key not in daily
        or key not in daily_units
        or not isinstance(daily[key], list)
        or not daily[key]
        for key in daily_keys
    ):
        raise WeatherProviderError("Open-Meteo returned incomplete daily data.")
    for key in daily_keys:
        _number({"value": daily[key][0]}, "value")
    observed_at = current.get("time")
    timezone_name = forecast.get("timezone")
    if not isinstance(observed_at, str) or not isinstance(timezone_name, str):
        raise WeatherProviderError("Open-Meteo returned incomplete timestamps.")

    hourly_keys = (
        "temperature_2m",
        "precipitation_probability",
        "precipitation",
        "weather_code",
    )
    hourly_times = hourly.get("time")
    if (
        not isinstance(hourly_times, list)
        or not hourly_times
        or any(not isinstance(value, str) for value in hourly_times)
        or any(
            key not in hourly
            or key not in hourly_units
            or not isinstance(hourly[key], list)
            or len(hourly[key]) != len(hourly_times)
            for key in hourly_keys
        )
    ):
        raise WeatherProviderError("Open-Meteo returned incomplete hourly data.")
    for key in hourly_keys:
        for value in hourly[key]:
            _number({"value": value}, "value")
    future_indices = [
        index
        for index, forecast_time in enumerate(hourly_times)
        if forecast_time >= observed_at
    ][:24]
    if not future_indices:
        raise WeatherProviderError("Open-Meteo returned no future forecast hours.")

    weather_code = int(_number(current, "weather_code"))
    current_summary = {
        "condition": WEATHER_CODES.get(weather_code, "Unknown conditions"),
        "is_day": bool(_number(current, "is_day")),
        "temperature": _number(current, "temperature_2m"),
        "apparent_temperature": _number(current, "apparent_temperature"),
        "relative_humidity": _number(current, "relative_humidity_2m"),
        "precipitation": _number(current, "precipitation"),
        "wind_speed": _number(current, "wind_speed_10m"),
        "wind_direction": _number(current, "wind_direction_10m"),
    }
    today_summary = {
        "date": daily["time"][0],
        "maximum_temperature": daily["temperature_2m_max"][0],
        "minimum_temperature": daily["temperature_2m_min"][0],
        "precipitation_sum": daily["precipitation_sum"][0],
        "precipitation_probability_max": daily[
            "precipitation_probability_max"
        ][0],
    }
    hourly_summary = [
        {
            "time": hourly_times[index],
            "temperature": hourly["temperature_2m"][index],
            "precipitation_probability": hourly[
                "precipitation_probability"
            ][index],
            "precipitation": hourly["precipitation"][index],
            "condition": WEATHER_CODES.get(
                int(hourly["weather_code"][index]),
                "Unknown conditions",
            ),
        }
        for index in future_indices
    ]
    return {
        "location": ", ".join(
            str(location.get(key, ""))
            for key in ("name", "admin1", "country")
            if location.get(key)
        ),
        "timezone": timezone_name,
        "observed_at": observed_at,
        "current": current_summary,
        "current_units": {
            "temperature": current_units["temperature_2m"],
            "apparent_temperature": current_units["apparent_temperature"],
            "relative_humidity": current_units["relative_humidity_2m"],
            "precipitation": current_units["precipitation"],
            "wind_speed": current_units["wind_speed_10m"],
            "wind_direction": current_units["wind_direction_10m"],
        },
        "today": today_summary,
        "today_units": {
            "temperature": daily_units["temperature_2m_max"],
            "precipitation": daily_units["precipitation_sum"],
            "precipitation_probability": daily_units[
                "precipitation_probability_max"
            ],
        },
        "hourly_forecast": hourly_summary,
        "alerts": build_weather_alerts(
            current_summary,
            today_summary,
            hourly_summary,
        ),
        "hourly_units": {
            "temperature": hourly_units["temperature_2m"],
            "precipitation_probability": hourly_units[
                "precipitation_probability"
            ],
            "precipitation": hourly_units["precipitation"],
        },
        "source": "Open-Meteo",
        "source_url": "https://open-meteo.com/",
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
