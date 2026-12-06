
import requests
import threading
import time
import json

from datetime import date, datetime, timedelta

from backend.services.database import get_database_connection


# Open-Meteo Historical Weather API
WEATHER_API_URL = "https://archive-api.open-meteo.com/v1/archive"

# Use ERA5-Land consistently for all five years
WEATHER_MODEL = "era5"

# Current forecast API
FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"


# Forecast cache settings
_FORECAST_CACHE = {}
_FORECAST_CACHE_LOCK = threading.Lock()

# Keep fresh forecasts in memory for 30 minutes.
_FORECAST_CACHE_TTL = 30 * 60

# Allow cached forecasts up to 24 hours old during API failures.
_FORECAST_STALE_MAX_AGE = 24 * 60 * 60

_FORECAST_TABLE_READY = False

# Prevent repeated API requests after an HTTP 429 response.
_FORECAST_RATE_LIMITED_UNTIL = 0


def _create_forecast_cache_table():
    """Create the persistent forecast cache table in TiDB."""

    connection = get_database_connection()

    if connection is None:
        return False

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS weather_forecast_cache (
                cache_key VARCHAR(50) PRIMARY KEY,
                latitude DOUBLE NOT NULL,
                longitude DOUBLE NOT NULL,
                forecast_json LONGTEXT NOT NULL,
                fetched_at DATETIME NOT NULL
            )
        """)

        connection.commit()
        return True

    except Exception as error:
        print("Forecast cache table error:", repr(error))
        return False

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


def _get_database_forecast(cache_key):
    """Retrieve a saved forecast and its age from TiDB."""

    connection = get_database_connection()

    if connection is None:
        return None

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                forecast_json,
                TIMESTAMPDIFF(
                    SECOND,
                    fetched_at,
                    UTC_TIMESTAMP()
                ) AS cache_age
            FROM weather_forecast_cache
            WHERE cache_key = %s
        """, (cache_key,))

        result = cursor.fetchone()

        if not result:
            return None

        forecast_json, cache_age = result

        if cache_age is None:
            return None

        forecast_data = json.loads(forecast_json)

        return {
            "data": forecast_data,
            "timestamp": time.time() - max(0, cache_age),
            "age": max(0, cache_age)
        }

    except Exception as error:
        print("Could not read forecast cache:", repr(error))
        return None

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


def _save_database_forecast(
    cache_key,
    latitude,
    longitude,
    forecast
):
    """Save a successful forecast permanently in TiDB."""

    connection = get_database_connection()

    if connection is None:
        return False

    cursor = None

    try:
        cursor = connection.cursor()

        forecast_json = json.dumps(forecast)

        cursor.execute("""
            INSERT INTO weather_forecast_cache (
                cache_key,
                latitude,
                longitude,
                forecast_json,
                fetched_at
            )
            VALUES (%s, %s, %s, %s, UTC_TIMESTAMP())
            ON DUPLICATE KEY UPDATE
                latitude = VALUES(latitude),
                longitude = VALUES(longitude),
                forecast_json = VALUES(forecast_json),
                fetched_at = UTC_TIMESTAMP()
        """, (
            cache_key,
            latitude,
            longitude,
            forecast_json
        ))

        connection.commit()

        print("Forecast saved in TiDB:", cache_key)

        return True

    except Exception as error:
        connection.rollback()
        print("Could not save forecast in TiDB:", repr(error))
        return False

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


def _fetch_current_and_seven_day_forecast(latitude, longitude):
    """Fetch current weather and seven-day forecast from Open-Meteo."""

    parameters = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,relative_humidity_2m,apparent_temperature,"
            "precipitation,weather_code,wind_speed_10m"
        ),
        "daily": (
            "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,precipitation_sum,"
            "wind_speed_10m_max"
        ),
        "forecast_days": 7,
        "timezone": "auto",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm"
    }

    response = requests.get(
        FORECAST_API_URL,
        params=parameters,
        timeout=25
    )

    response.raise_for_status()

    payload = response.json()

    current = payload.get("current") or {}
    daily = payload.get("daily") or {}

    required_current = [
        "time",
        "temperature_2m",
        "relative_humidity_2m",
        "apparent_temperature",
        "precipitation",
        "weather_code",
        "wind_speed_10m"
    ]

    if any(current.get(key) is None for key in required_current):
        raise ValueError("Current weather data is incomplete.")

    dates = daily.get("time") or []

    daily_fields = [
        "weather_code",
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_probability_max",
        "precipitation_sum",
        "wind_speed_10m_max"
    ]

    if len(dates) != 7 or any(
        len(daily.get(field, [])) != 7
        for field in daily_fields
    ):
        raise ValueError("The seven-day forecast is incomplete.")

    forecast_days = []

    for index, forecast_date in enumerate(dates):
        forecast_days.append({
            "date": forecast_date,
            "weather_code": daily["weather_code"][index],
            "temperature_max": daily["temperature_2m_max"][index],
            "temperature_min": daily["temperature_2m_min"][index],
            "precipitation_probability":
                daily["precipitation_probability_max"][index],
            "precipitation": daily["precipitation_sum"][index],
            "wind_speed_max": daily["wind_speed_10m_max"][index]
        })

    return {
        "timezone": payload.get("timezone", ""),
        "current": {
            "time": current["time"],
            "temperature": current["temperature_2m"],
            "feels_like": current["apparent_temperature"],
            "humidity": current["relative_humidity_2m"],
            "precipitation": current["precipitation"],
            "wind_speed": current["wind_speed_10m"],
            "weather_code": current["weather_code"]
        },
        "daily": forecast_days
    }




def get_current_and_seven_day_forecast(latitude, longitude):
    """
    Return current and seven-day weather forecast.

    1. Check in-memory cache.
    2. Check persistent TiDB cache.
    3. Fetch fresh data from Open-Meteo.
    4. If API fails or is rate-limited, use saved data
       up to 24 hours old.
    """

    global _FORECAST_TABLE_READY
    global _FORECAST_RATE_LIMITED_UNTIL

    latitude = float(latitude)
    longitude = float(longitude)

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Invalid location coordinates.")

    cache_key = f"{round(latitude, 2)}:{round(longitude, 2)}"
    current_time = time.time()

    with _FORECAST_CACHE_LOCK:

        cached_entry = _FORECAST_CACHE.get(cache_key)

        # 1. Check fresh in-memory cache.
        if cached_entry:
            cache_age = current_time - cached_entry["timestamp"]

            if cache_age < _FORECAST_CACHE_TTL:
                print(
                    "Returning in-memory forecast:",
                    cache_key,
                    "Age:",
                    round(cache_age / 60, 1),
                    "minutes"
                )
                return cached_entry["data"]

        # 2. Initialize persistent cache table if necessary.
        if not _FORECAST_TABLE_READY:
            _FORECAST_TABLE_READY = _create_forecast_cache_table()

        # Try reading TiDB even if table initialization failed.
        # This also helps if the table already exists but creation
        # was unsuccessful for another reason.
        database_entry = _get_database_forecast(cache_key)

        if database_entry:
            cached_entry = {
                "timestamp": database_entry["timestamp"],
                "data": database_entry["data"]
            }

            _FORECAST_CACHE[cache_key] = cached_entry

            print(
                "TiDB forecast found:",
                cache_key,
                "Age:",
                round(database_entry["age"] / 60, 1),
                "minutes"
            )

            if database_entry["age"] < _FORECAST_CACHE_TTL:
                print("Returning fresh TiDB forecast.")
                return database_entry["data"]

        else:
            print("No saved TiDB forecast found:", cache_key)

        # 3. Check whether Open-Meteo recently rate-limited us.
        current_time = time.time()

        if current_time < _FORECAST_RATE_LIMITED_UNTIL:
            remaining = int(_FORECAST_RATE_LIMITED_UNTIL - current_time)

            print(
                "Open-Meteo rate-limit cooldown active.",
                "Remaining seconds:",
                remaining
            )

            if cached_entry:
                cache_age = current_time - cached_entry["timestamp"]

                if cache_age < _FORECAST_STALE_MAX_AGE:
                    print(
                        "Returning stale cached forecast:",
                        round(cache_age / 60, 1),
                        "minutes old"
                    )
                    return cached_entry["data"]

            raise requests.exceptions.HTTPError(
                "Open-Meteo rate limit cooldown is active "
                "and no usable cached forecast is available."
            )

        # 4. Request fresh forecast.
        try:
            print("Fetching forecast from Open-Meteo:", cache_key)

            forecast = _fetch_current_and_seven_day_forecast(
                latitude,
                longitude
            )

            # Reset rate-limit cooldown after success.
            _FORECAST_RATE_LIMITED_UNTIL = 0

            # Update in-memory cache.
            new_entry = {
                "timestamp": time.time(),
                "data": forecast
            }

            _FORECAST_CACHE[cache_key] = new_entry

            # Save successful forecast in TiDB.
            if _FORECAST_TABLE_READY:
                _save_database_forecast(
                    cache_key,
                    latitude,
                    longitude,
                    forecast
                )

            print("Forecast successfully cached:", cache_key)

            return forecast

        except requests.exceptions.RequestException as error:

            print(
                "Open-Meteo forecast request failed:",
                repr(error)
            )

            # 5. If the API returned HTTP 429, start cooldown.
            if (
                isinstance(error, requests.exceptions.HTTPError)
                and error.response is not None
                and error.response.status_code == 429
            ):
                retry_after = error.response.headers.get("Retry-After")

                try:
                    cooldown = int(retry_after) if retry_after else 120
                except (ValueError, TypeError):
                    cooldown = 120

                # Never use a cooldown shorter than 60 seconds.
                cooldown = max(60, cooldown)

                _FORECAST_RATE_LIMITED_UNTIL = (
                    time.time() + cooldown
                )

                print(
                    "Open-Meteo returned 429.",
                    "Cooldown seconds:",
                    cooldown
                )

            # 6. Use the last saved forecast if it is not too old.
            if cached_entry:

                cache_age = time.time() - cached_entry["timestamp"]

                print(
                    "Cached forecast age:",
                    round(cache_age / 60, 1),
                    "minutes"
                )

                if cache_age < _FORECAST_STALE_MAX_AGE:
                    print(
                        "Returning saved forecast as fallback:",
                        cache_key
                    )

                    return cached_entry["data"]

            print("No usable cached forecast is available.")
            raise


def get_location_coordinates(location):
    """
    Find location coordinates using Open-Meteo.
    Use known coordinates as a fallback when needed.
    """

    geocoding_url = "https://geocoding-api.open-meteo.com/v1/search"

    # Try different search formats.
    search_names = [
        location,
        f"{location}, Telangana"
    ]

    for search_name in search_names:

        parameters = {
            "name": search_name,
            "count": 10,
            "language": "en",
            "format": "json",
            "countryCode": "IN"
        }

        response = requests.get(
            geocoding_url,
            params=parameters,
            timeout=20
        )

        response.raise_for_status()

        location_data = response.json()

        results = location_data.get("results", [])

        for result in results:

            if result.get("country_code") == "IN":

                print("Location found:", result["name"])

                return (
                    result["latitude"],
                    result["longitude"],
                    result["name"]
                )

    # Fallback for locations not found by geocoding.
    known_locations = {
        "kamareddy": {
            "latitude": 18.3167,
            "longitude": 78.3500,
            "name": "Kamareddy"
        }
    }

    location_key = location.strip().lower()

    if location_key in known_locations:

        result = known_locations[location_key]

        print("Using saved coordinates for:", result["name"])

        return (
            result["latitude"],
            result["longitude"],
            result["name"]
        )

    raise ValueError(
        "Location not found. Please check the spelling "
        "or enter a nearby major town."
    )


def get_completed_seasons(season, number_of_years=5):
    """
    Find the previous five completed Kharif or Rabi seasons.

    Kharif: June 1 to October 31.
    Rabi: November 1 to March 31.
    """

    today = date.today()

    # Allow a short delay for historical weather data updates.
    data_cutoff = today - timedelta(days=7)

    completed_seasons = []

    # Search backwards for completed seasons.
    for year in range(today.year, today.year - 20, -1):

        if season.lower() == "kharif":

            start_date = date(year, 6, 1)
            end_date = date(year, 10, 31)

            season_name = f"Kharif {year}"

        elif season.lower() == "rabi":

            start_date = date(year - 1, 11, 1)
            end_date = date(year, 3, 31)

            season_name = f"Rabi {year}"

        else:
            raise ValueError("Season must be Kharif or Rabi.")

        if end_date <= data_cutoff:

            completed_seasons.append({
                "name": season_name,
                "start_date": start_date,
                "end_date": end_date
            })

        if len(completed_seasons) == number_of_years:
            break

    if len(completed_seasons) < number_of_years:
        raise ValueError("Could not find five completed seasons.")

    # Arrange seasons from oldest to newest.
    completed_seasons.reverse()

    return completed_seasons


def get_historical_weather(location, season, latitude=None, longitude=None):
    """
    Calculate five-year seasonal weather averages
    for the selected location.
    """

    # Step 1: Use selected coordinates if provided.
# Otherwise, search for the location name (used by the standalone test).

    if latitude is None or longitude is None:

        latitude, longitude, place_name = get_location_coordinates(location)

    else:

        latitude = float(latitude)
        longitude = float(longitude)
        place_name = location

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Invalid location coordinates.")

    # Step 2: Find the previous five completed seasons.
    seasons = get_completed_seasons(season, 5)

    # Get the full date range needed for the API request.
    start_date = seasons[0]["start_date"]
    end_date = seasons[-1]["end_date"]

    parameters = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "daily": (
            "temperature_2m_mean,"
            "relative_humidity_2m_mean,"
            "precipitation_sum"
        ),
        "timezone": "auto",
        "models": WEATHER_MODEL
    }

    # Step 3: Request historical weather.
    response = requests.get(
        WEATHER_API_URL,
        params=parameters,
        timeout=60
    )

    response.raise_for_status()

    weather_data = response.json()

    daily_data = weather_data.get("daily")

    if not daily_data:
        raise ValueError("Historical weather data is unavailable.")

    dates = daily_data["time"]
    temperatures = daily_data["temperature_2m_mean"]
    humidities = daily_data["relative_humidity_2m_mean"]
    rainfall_values = daily_data["precipitation_sum"]

    # Step 4: Calculate the average for each season.
    seasonal_temperatures = []
    seasonal_humidities = []
    seasonal_rainfalls = []

    for current_season in seasons:

        season_temperatures = []
        season_humidities = []
        season_rainfall = []

        for index, weather_date in enumerate(dates):

            recorded_date = datetime.strptime(
                weather_date, "%Y-%m-%d"
            ).date()

            # Include only dates belonging to this season.
            if (
                current_season["start_date"]
                <= recorded_date
                <= current_season["end_date"]
            ):

                temperature = temperatures[index]
                humidity = humidities[index]
                rainfall = rainfall_values[index]

                if temperature is not None:
                    season_temperatures.append(temperature)

                if humidity is not None:
                    season_humidities.append(humidity)

                if rainfall is not None:
                    season_rainfall.append(rainfall)

        if not season_temperatures:
            raise ValueError(
                f"Temperature data missing for {current_season['name']}."
            )

        if not season_humidities:
            raise ValueError(
                f"Humidity data missing for {current_season['name']}."
            )

        if not season_rainfall:
            raise ValueError(
                f"Rainfall data missing for {current_season['name']}."
            )

        # Calculate this season's average temperature and humidity.
        seasonal_temperatures.append(
            sum(season_temperatures) / len(season_temperatures)
        )

        seasonal_humidities.append(
            sum(season_humidities) / len(season_humidities)
        )

        # Calculate the total rainfall for this season.
        seasonal_rainfalls.append(sum(season_rainfall))

    # Step 5: Calculate the average across five seasons.
    average_temperature = (
        sum(seasonal_temperatures) / len(seasonal_temperatures)
    )

    average_humidity = (
        sum(seasonal_humidities) / len(seasonal_humidities)
    )

    average_rainfall = (
    sum(seasonal_rainfalls) / len(seasonal_rainfalls)
)
    average_monthly_rainfall = average_rainfall / 5
    adjusted_rainfall = average_monthly_rainfall + 10
    # Step 6: Return the weather report.
    return {
        "location": place_name,
        "latitude": latitude,
        "longitude": longitude,
        "season": season.capitalize(),
        "years": [item["name"] for item in seasons],
        "temperature": round(average_temperature, 2),
        "humidity": round(average_humidity, 2),
        "rainfall": round(adjusted_rainfall, 2)
    }


# Test the historical weather service.
if __name__ == "__main__":

    location = input("Enter location: ").strip()

    season = input(
        "Select season (Kharif/Rabi): "
    ).strip()

    try:

        weather = get_historical_weather(location, season)

        print("\nFIVE-YEAR HISTORICAL WEATHER REPORT")
        print("-----------------------------------")

        print("Location:", weather["location"])
        print("Season:", weather["season"])
        print("Years:", ", ".join(weather["years"]))

        print(
            "Average Temperature:",
            weather["temperature"], "°C"
        )

        print(
            "Average Humidity:",
            weather["humidity"], "%"
        )

        print(
            "Average Seasonal Rainfall:",
            weather["rainfall"], "mm"
        )

    except Exception as error:

        print("\nUnable to retrieve weather data.")
        print("Reason:", error)
