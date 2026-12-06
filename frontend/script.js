const $ = id => document.getElementById(id);

let selectedLocation = null;
let searchTimer = null;

window.weatherData = null;
window.forecastData = null;
window.lastPrediction = null;
window.latestTrendData = null;
window.predictionHistory = [];
window.climateRiskMessages = [];


function getSelectedSeason() {
    return document.querySelector('input[name="seasonSelect"]:checked')?.value || "";
}


function setLocationOutput(location, details = {}) {
    const box = $("selectedLocation");
    box.replaceChildren();

    const kicker = document.createElement("span");
    kicker.className = "output-kicker";
    kicker.textContent = "SELECTED LOCATION";

    const name = document.createElement("strong");
    name.textContent = location.name;

    const district = document.createElement("p");
    district.textContent = `District: ${details.district || "Unavailable"}`;

    const state = document.createElement("p");
    state.textContent =
        `State: ${details.state || location.state || "Unavailable"}`;

    const coordinates = document.createElement("p");
    coordinates.textContent =
        `Latitude: ${location.latitude}, Longitude: ${location.longitude}`;

    box.append(kicker, name, district, state, coordinates);
}


$("locationInput").addEventListener("input", function () {
    clearTimeout(searchTimer);
    const query = this.value.trim();

    $("suggestions").replaceChildren();
    $("suggestions").style.display = "none";

    selectedLocation = null;
    window.selectedLocation = null;
    window.weatherData = null;
    window.forecastData = null;
    window.latestTrendData = null;
    window.lastPrediction = null;

    $("selectedLocation").textContent = "No location selected";
    $("weatherResults").hidden = true;
    $("currentWeather").hidden = true;
    $("sevenDayForecast").replaceChildren();
    $("trendChartPanel").hidden = true;
    $("climateRiskList").replaceChildren();
    $("climateRiskChart").replaceChildren();

    $("predictionExplanation").innerHTML =
        "<li>Supporting soil and weather comparisons appear after a prediction.</li>";
    $("explanationTitle").textContent = "Soil & Weather Insights";
    $("explanationIntro").textContent =
        "Make a prediction to compare entered values with crop examples in the training data.";
    $("climateRiskStatus").textContent =
        "Select a location to review forecast risks.";
    $("trendsStatus").textContent =
        "Select a location to load its saved trends.";
    $("weatherStatus").textContent =
        "Select a location. Kharif historical weather loads automatically.";
    $("forecastStatus").textContent =
        "Select a location to load its current weather and forecast.";

    if (query.length >= 2) {
        searchTimer = setTimeout(() => searchLocations(query), 400);
    }
});




async function searchLocations(query) {
    const box = $("suggestions");

    try {
        // Search the Flask backend and Photon independently.
        const results = await Promise.allSettled([
            fetch(`/search-location?q=${encodeURIComponent(query)}`)
                .then(async response => {
                    if (!response.ok) {
                        throw new Error("Backend search failed");
                    }
                    const data = await response.json();
                    return data.suggestions || [];
                }),

            (async () => {
                const params = new URLSearchParams({
                    q: query,
                    limit: "20",
                    lang: "en"
                });

                const response = await fetch(
                    `https://photon.komoot.io/api/?${params}`
                );

                if (!response.ok) {
                    throw new Error("Photon search failed");
                }

                const data = await response.json();

                return (data.features || [])
                    .map(feature => {
                        const props = feature.properties || {};
                        const coords = feature.geometry?.coordinates || [];

                        if (coords.length < 2) return null;

                        const country = String(
                            props.country || ""
                        ).toLowerCase();

                        const countryCode = String(
                            props.countrycode || ""
                        ).toLowerCase();

                        if (country !== "india" && countryCode !== "in") {
                            return null;
                        }

                        const name = props.name || "";
                        const placeType = String(
                            props.type || ""
                        ).toLowerCase();

                        const osmKey = String(
                            props.osm_key || ""
                        ).toLowerCase();

                        if (!name) return null;

                        if (
                            ["street", "postcode"].includes(placeType) ||
                            (placeType === "house" &&
                             name.toLowerCase() !== query.toLowerCase()) ||
                            ["highway", "building"].includes(osmKey)
                        ) {
                            return null;
                        }

                        return {
                            name,
                            district: props.district || "",
                            county: props.county || "",
                            state: props.state || "",
                            place_type: placeType,
                            latitude: coords[1],
                            longitude: coords[0]
                        };
                    })
                    .filter(Boolean);
            })()
        ]);

        let suggestions = [];

        results.forEach(result => {
            if (result.status === "fulfilled") {
                suggestions.push(...result.value);
            } else {
                console.warn("Location search source failed:", result.reason);
            }
        });

        // Remove duplicate locations.
        const unique = new Map();

        suggestions.forEach(location => {
            if (
                !location.name ||
                !Number.isFinite(Number(location.latitude)) ||
                !Number.isFinite(Number(location.longitude))
            ) {
                return;
            }

            const key = [
                location.name.trim().toLowerCase(),
                Number(location.latitude).toFixed(4),
                Number(location.longitude).toFixed(4)
            ].join("|");

            if (!unique.has(key)) {
                unique.set(key, location);
            }
        });

        suggestions = [...unique.values()];

        // Put exact and partial matches first.
        const normalizedQuery = query.trim().toLowerCase();

        suggestions.sort((a, b) => {
            const aName = a.name.toLowerCase();
            const bName = b.name.toLowerCase();

            const aScore =
                aName === normalizedQuery ? 2 :
                aName.includes(normalizedQuery) ? 1 : 0;

            const bScore =
                bName === normalizedQuery ? 2 :
                bName.includes(normalizedQuery) ? 1 : 0;

            return bScore - aScore;
        });

        displaySuggestions(suggestions);

    } catch (error) {
        console.error("Location search error:", error);

        box.replaceChildren();

        const item = document.createElement("div");
        item.className = "suggestion-item";
        item.textContent =
            "Unable to search locations. Please try again.";

        box.appendChild(item);
        box.style.display = "block";
    }
}


function displaySuggestions(locations) {
    const box = $("suggestions");
    box.replaceChildren();

    if (!locations || locations.length === 0) {
        const item = document.createElement("div");
        item.className = "suggestion-item";
        item.textContent = "No matching locations found";
        box.appendChild(item);
        box.style.display = "block";
        return;
    }

    locations.forEach(location => {
        const item = document.createElement("div");
        item.className = "suggestion-item";

        const name = document.createElement("div");
        name.className = "suggestion-name";
        name.textContent = location.name;

        const details = document.createElement("div");
        details.className = "suggestion-details";
        details.textContent = [
            location.district
                ? `District: ${location.district}`
                : location.county || "",
            location.state || "",
            "India"
        ].filter(Boolean).join(" · ");

        item.append(name, details);

        item.addEventListener("click", () => {
            selectLocation(location);
        });

        box.appendChild(item);
    });

    box.style.display = "block";
}


async function selectLocation(location) {
    $("locationInput").value = location.name;
    $("suggestions").style.display = "none";
    $("selectedLocation").textContent = "Loading location details...";

    selectedLocation = {
        name: location.name,
        latitude: location.latitude,
        longitude: location.longitude,
        state: location.state || ""
    };
    window.selectedLocation = selectedLocation;

    window.weatherData = null;
    window.forecastData = null;
    window.latestTrendData = null;
    $("weatherResults").hidden = true;

    try {
        const params = new URLSearchParams({
            lat: location.latitude,
            lon: location.longitude
        });
        const response = await fetch(`/location-details?${params}`);
        const details = await response.json();

        if (response.ok) {
            selectedLocation = { ...selectedLocation, ...details };
            window.selectedLocation = selectedLocation;
            setLocationOutput(location, details);
        } else {
            setLocationOutput(location);
        }
    } catch (error) {
        console.error("Location details error:", error);
        setLocationOutput(location);
    }

    // Automatically fetch the currently selected season's historical weather.
    getHistoricalWeather();

    // Load current/future weather and saved trends for the selected location.
    loadCurrentForecast(selectedLocation);
    loadPredictionTrends();
}


// Changing the side-by-side Kharif/Rabi choice updates historical weather.
document.querySelectorAll('input[name="seasonSelect"]').forEach(input => {
    input.addEventListener("change", () => {
        window.weatherData = null;
        $("weatherResults").hidden = true;

        if (selectedLocation) {
            getHistoricalWeather();
        } else {
            $("weatherStatus").textContent =
                "Select a location to retrieve historical weather.";
        }
    });
});


function weatherCodeDetails(code) {
    const map = {
        0: ["Clear sky", "☀️"], 1: ["Mainly clear", "🌤️"],
        2: ["Partly cloudy", "⛅"], 3: ["Overcast", "☁️"],
        45: ["Fog", "🌫️"], 48: ["Rime fog", "🌫️"],
        51: ["Light drizzle", "🌦️"], 53: ["Drizzle", "🌦️"],
        55: ["Heavy drizzle", "🌧️"], 56: ["Freezing drizzle", "🌧️"],
        57: ["Heavy freezing drizzle", "🌧️"], 61: ["Light rain", "🌦️"],
        63: ["Rain", "🌧️"], 65: ["Heavy rain", "🌧️"],
        66: ["Freezing rain", "🌧️"], 67: ["Heavy freezing rain", "🌧️"],
        71: ["Light snow", "🌨️"], 73: ["Snow", "🌨️"],
        75: ["Heavy snow", "❄️"], 77: ["Snow grains", "🌨️"],
        80: ["Rain showers", "🌦️"], 81: ["Showers", "🌧️"],
        82: ["Heavy showers", "🌧️"], 85: ["Snow showers", "🌨️"],
        86: ["Heavy snow showers", "❄️"], 95: ["Thunderstorm", "⛈️"],
        96: ["Thunderstorm with hail", "⛈️"],
        99: ["Thunderstorm with heavy hail", "⛈️"]
    };
    return map[Number(code)] || ["Conditions unavailable", "🌤️"];
}


async function loadCurrentForecast(location) {
    if (!location) return;

    $("currentWeather").hidden = true;
    $("sevenDayForecast").replaceChildren();
    $("forecastStatus").textContent = "Loading forecast...";

    try {
        const params = new URLSearchParams({
            lat: location.latitude,
            lon: location.longitude
        });
        const response = await fetch(`/current-forecast?${params}`);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Could not load forecast.");
        }

        window.forecastData = data;
        displayCurrentWeather(data.current, data.timezone);
        displayForecast(data.daily || []);
        drawForecastChart(data.daily || []);
        renderClimateRisk(data.daily || []);

        $("forecastStatus").textContent =
            `Forecast for ${location.name}. Times use ${data.timezone || "local time"}.`;
    } catch (error) {
        $("forecastStatus").textContent = `Forecast error: ${error.message}`;
        $("climateRiskStatus").textContent = "Forecast risk data is unavailable.";
        $("climateRiskList").replaceChildren();
        $("climateRiskChart").replaceChildren();
    }
}


function displayCurrentWeather(current, timezone) {
    if (!current) return;

    const [description, icon] = weatherCodeDetails(current.weather_code);
    $("currentWeatherIcon").textContent = icon;
    $("currentWeatherDescription").textContent = description;
    $("currentWeatherTime").textContent =
        `Updated ${String(current.time || "").replace("T", " ")} ${timezone || ""}`;
    $("currentTemperature").textContent = `${current.temperature ?? "—"}°C`;
    $("currentFeelsLike").textContent = `${current.feels_like ?? "—"}°C`;
    $("currentHumidity").textContent = `${current.humidity ?? "—"}%`;
    $("currentWind").textContent = `${current.wind_speed ?? "—"} km/h`;
    $("currentPrecipitation").textContent =
        `${current.precipitation ?? "—"} mm`;
    $("currentWeather").hidden = false;
}


function displayForecast(days) {
    const grid = $("sevenDayForecast");
    grid.replaceChildren();

    days.forEach(day => {
        const [description, iconText] = weatherCodeDetails(day.weather_code);
        const parts = String(day.date).split("-").map(Number);
        const date = new Date(parts[0], parts[1] - 1, parts[2], 12);

        const card = document.createElement("article");
        card.className = "forecast-day-card";

        const dayName = document.createElement("h3");
        dayName.textContent =
            date.toLocaleDateString([], { weekday: "short" });

        const icon = document.createElement("div");
        icon.className = "forecast-day-icon";
        icon.textContent = iconText;

        const condition = document.createElement("p");
        condition.className = "forecast-condition";
        condition.textContent = description;

        const temperature = document.createElement("p");
        temperature.className = "forecast-temperature";
        temperature.textContent =
            `${day.temperature_max ?? "—"}° / ${day.temperature_min ?? "—"}°C`;

        const rainChance = document.createElement("p");
        rainChance.className = "forecast-detail";
        rainChance.textContent =
            `Rain chance: ${day.precipitation_probability ?? "—"}%`;

        const rainfall = document.createElement("p");
        rainfall.className = "forecast-detail";
        rainfall.textContent = `Rain: ${day.precipitation ?? "—"} mm`;

        card.append(dayName, icon, condition, temperature, rainChance, rainfall);
        grid.appendChild(card);
    });
}


function renderClimateRisk(days) {
    const list = $("climateRiskList");
    list.replaceChildren();
    window.climateRiskMessages = [];

    if (!days.length) {
        $("climateRiskStatus").textContent = "No forecast data is available.";
        $("climateRiskChart").replaceChildren();
        return;
    }

    const clamp = value => Math.max(0, Math.min(100, Number(value) || 0));

    const chartData = days.map(day => {
        const maxTemp = Number(day.temperature_max) || 0;
        const rainfall = Number(day.precipitation) || 0;
        const rainProbability = Number(day.precipitation_probability) || 0;
        const windSpeed = Number(day.wind_speed_max) || 0;

        return {
            date: day.date,
            heat: clamp(((maxTemp - 28) / 14) * 100),
            rain: clamp((rainfall / 50) * rainProbability),
            wind: clamp((windSpeed / 60) * 100),
            maxTemp,
            rainfall,
            rainProbability,
            windSpeed
        };
    });

    drawClimateRiskChart(chartData);

    const alerts = [];
    const hottest = chartData.reduce(
        (best, day) => day.maxTemp > best.maxTemp ? day : best,
        chartData[0]
    );
    const wettest = chartData.reduce(
        (best, day) => day.rainfall > best.rainfall ? day : best,
        chartData[0]
    );
    const windiest = chartData.reduce(
        (best, day) => day.windSpeed > best.windSpeed ? day : best,
        chartData[0]
    );
    const totalRain = chartData.reduce((sum, day) => sum + day.rainfall, 0);

    if (hottest.maxTemp >= 35) {
        alerts.push({
            level: hottest.maxTemp >= 38 ? "high" : "medium",
            text: `Heat signal: up to ${hottest.maxTemp}°C is forecast on ${hottest.date}.`
        });
    }

    if (wettest.rainfall >= 50 ||
        (wettest.rainProbability >= 80 && wettest.rainfall >= 25)) {
        alerts.push({
            level: "high",
            text: `Heavy-rain signal: about ${wettest.rainfall} mm is forecast on ${wettest.date}.`
        });
    }

    if (windiest.windSpeed >= 40) {
        alerts.push({
            level: "medium",
            text: `Wind signal: up to ${windiest.windSpeed} km/h is forecast on ${windiest.date}.`
        });
    }

    if (totalRain < 1 && hottest.maxTemp >= 32) {
        alerts.push({
            level: "medium",
            text: "Dry-week signal: little rainfall is forecast alongside warm temperatures."
        });
    }

    if (!alerts.length) {
        alerts.push({
            level: "low",
            text: "No high-heat, heavy-rain or strong-wind signal was found in this forecast."
        });
    }

    window.climateRiskMessages = alerts.map(item => item.text);
    $("climateRiskStatus").textContent =
        `Forecast screening for the next ${days.length} days:`;

    alerts.forEach(alert => {
        const row = document.createElement("div");
        row.className = `risk-item ${alert.level}`;

        const dot = document.createElement("span");
        dot.className = "risk-dot";

        const message = document.createElement("span");
        message.textContent = alert.text;

        row.append(dot, message);
        list.appendChild(row);
    });
}


function drawClimateRiskChart(days) {
    const svg = $("climateRiskChart");
    const ns = "http://www.w3.org/2000/svg";
    const width = 700;
    const height = 260;
    const margin = { top: 24, right: 18, bottom: 48, left: 42 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const baseY = margin.top + plotHeight;
    const series = [
        { key: "heat", color: "#e45c4f" },
        { key: "rain", color: "#3985c6" },
        { key: "wind", color: "#e5a12b" }
    ];

    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);

    function add(tag, attrs, text) {
        const element = document.createElementNS(ns, tag);
        Object.entries(attrs).forEach(([key, value]) =>
            element.setAttribute(key, value)
        );
        if (text !== undefined) element.textContent = text;
        svg.appendChild(element);
        return element;
    }

    [0, 25, 50, 75, 100].forEach(value => {
        const y = margin.top + plotHeight * (1 - value / 100);

        add("line", {
            x1: margin.left, y1: y,
            x2: width - margin.right, y2: y,
            stroke: "#e2eae1", "stroke-width": 1
        });

        add("text", {
            x: margin.left - 7, y: y + 4,
            "text-anchor": "end", fill: "#718071", "font-size": 10
        }, `${value}`);
    });

    const groupWidth = plotWidth / days.length;
    const barWidth = Math.min(13, groupWidth / 4);

    days.forEach((day, dayIndex) => {
        const center = margin.left + groupWidth * (dayIndex + 0.5);

        series.forEach((item, seriesIndex) => {
            const score = Math.max(0, Math.min(100, day[item.key]));
            const barHeight = plotHeight * score / 100;
            const x = center + (seriesIndex - 1) * (barWidth + 3) - barWidth / 2;
            const y = baseY - barHeight;

            const bar = add("rect", {
                x, y,
                width: barWidth,
                height: Math.max(barHeight, 1),
                rx: 3,
                fill: item.color
            });

            const title = document.createElementNS(ns, "title");
            title.textContent =
                `${day.date}: ${item.key} indicator ${score.toFixed(0)}%`;
            bar.appendChild(title);
        });

        const dateParts = String(day.date).split("-");
        const dateLabel = dateParts.length === 3
            ? `${dateParts[1]}/${dateParts[2]}`
            : String(day.date);

        add("text", {
            x: center,
            y: height - 17,
            "text-anchor": "middle",
            fill: "#718071",
            "font-size": 9
        }, dateLabel);
    });
}


async function getHistoricalWeather() {
    if (!selectedLocation) {
        $("weatherStatus").textContent = "Select a location first.";
        return;
    }

    const season = getSelectedSeason();
    if (!season) {
        $("weatherStatus").textContent = "Select Kharif or Rabi.";
        return;
    }

    $("weatherResults").hidden = true;
    $("weatherStatus").textContent =
        `Loading historical ${season} weather for ${selectedLocation.name}...`;

    try {
        const params = new URLSearchParams({
            location: selectedLocation.name,
            lat: selectedLocation.latitude,
            lon: selectedLocation.longitude,
            season
        });

        const response = await fetch(`/get-weather?${params}`);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Historical weather could not be loaded.");
        }

        window.weatherData = data;
        $("weatherLocation").textContent = `Weather Report — ${data.location}`;
        $("weatherSeasonBadge").textContent = data.season || season;
        $("weatherYears").textContent =
            `Historical years: ${(data.years || []).join(", ")}`;
        $("temperatureValue").textContent = `${data.temperature} °C`;
        $("humidityValue").textContent = `${data.humidity} %`;
        $("rainfallValue").textContent = `${data.rainfall} mm`;
        $("weatherResults").hidden = false;
        $("weatherStatus").textContent =
            `${data.season || season} historical weather loaded for ${selectedLocation.name}.`;
    } catch (error) {
        $("weatherStatus").textContent = `Weather error: ${error.message}`;
    }
}


function readSoilValues() {
    const specs = [
        ["nitrogen", 0, 140, "Nitrogen"],
        ["phosphorus", 5, 145, "Phosphorus"],
        ["potassium", 5, 205, "Potassium"],
        ["soilPH", 3.504752314, 9.93509073, "Soil pH"]
    ];
    const values = {};

    for (const [id, min, max, label] of specs) {
        const raw = $(id).value;
        const value = Number(raw);

        if (raw === "" || !Number.isFinite(value)) {
            $("predictionStatus").textContent = `Enter a valid ${label} value.`;
            $(id).focus();
            return null;
        }

        if (value < min || value > max) {
            $("predictionStatus").textContent =
                `${label} must be between ${min} and ${max}.`;
            $(id).focus();
            return null;
        }

        values[id === "soilPH" ? "ph" : id] = value;
    }

    return values;
}


$("predictCropBtn").addEventListener("click", runCropPrediction);


async function runCropPrediction() {
    const soil = readSoilValues();
    if (!soil) return;

    if (!selectedLocation) {
        $("predictionStatus").textContent = "Select a location first.";
        return;
    }

    const season = getSelectedSeason();
    if (!season) {
        $("predictionStatus").textContent = "Select Kharif or Rabi first.";
        return;
    }

    if (!window.weatherData) {
        $("predictionStatus").textContent =
            "Wait for historical weather to load before predicting crops.";
        return;
    }

    const payload = {
        ...soil,
        location: selectedLocation.name,
        season,
        soil_type: "Not specified",
        source: "Manual soil entry",
        temperature: Number(window.weatherData.temperature),
        humidity: Number(window.weatherData.humidity),
        rainfall: Number(window.weatherData.rainfall)
    };

    $("predictCropBtn").disabled = true;
    $("cropResult").hidden = true;
    $("predictionStatus").textContent = "Calculating recommendations...";

    try {
        const response = await fetch("/predict-crop", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "Crop prediction failed.");
        }

        renderCropRecommendations(data.recommendations || []);
        renderExplanation(data.crop, data.explanations || []);

        window.lastPrediction = {
            payload,
            recommendations: data.recommendations || [],
            explanations: data.explanations || [],
            savedAt: new Date().toISOString()
        };

        $("historyStatus").textContent = data.message || "";
        $("cropResult").hidden = false;
        $("predictionStatus").textContent = "Prediction complete.";
        loadPredictionTrends();
    } catch (error) {
        $("predictionStatus").textContent = `Prediction error: ${error.message}`;
    } finally {
        $("predictCropBtn").disabled = false;
    }
}


function cropEmoji(name) {
    const key = String(name).toLowerCase().replace(/[\s_-]/g, "");
    const icons = {
        rice: "🌾", maize: "🌽", chickpea: "🫘", kidneybeans: "🫘",
        pigeonpeas: "🫘", mothbeans: "🫘", mungbean: "🫘",
        blackgram: "🫘", lentil: "🫘", pomegranate: "🍎",
        banana: "🍌", mango: "🥭", grapes: "🍇", watermelon: "🍉",
        muskmelon: "🍈", apple: "🍎", orange: "🍊", papaya: "🍈",
        coconut: "🥥", cotton: "☁️", jute: "🌿", coffee: "☕"
    };
    return icons[key] || "🌱";
}


function renderCropRecommendations(items) {
    const grid = $("cropRecommendations");
    grid.replaceChildren();

    items.slice(0, 3).forEach((item, index) => {
        const card = document.createElement("article");
        card.className = `crop-card${index === 0 ? " best-match" : ""}`;

        const image = document.createElement("div");
        image.className = "crop-card-image";
        image.textContent = cropEmoji(item.crop);
        image.setAttribute("aria-hidden", "true");

        const body = document.createElement("div");
        body.className = "crop-card-body";

        const badge = document.createElement("span");
        badge.className = "crop-card-rank";
        badge.textContent = index === 0 ? "★ Best match" : `Option ${index + 1}`;

        const name = document.createElement("h4");
        name.textContent = item.crop;

        const score = document.createElement("p");
        score.className = "crop-card-score";
        score.textContent =
            `Model score: ${(Number(item.score || 0) * 100).toFixed(1)}%`;

        body.append(badge, name, score);
        card.append(image, body);
        grid.appendChild(card);
    });
}

function renderExplanation(crop, explanations) {
    $("explanationTitle").textContent =
        crop ? `Crop-specific Insights for ${crop}` : "Crop Insights";

    $("explanationIntro").textContent =
        "Agricultural assessment of soil nutrients, soil pH and weather conditions, explaining why this crop was recommended and what should be verified in the field.";
    const list = $("predictionExplanation");
    list.replaceChildren();

    (explanations || []).slice(0, 5).forEach(item => {
        const li = document.createElement("li");
        li.textContent = typeof item === "string"
            ? item
            : (item.insight || item.text || "Crop insight unavailable.");
        list.appendChild(li);
    });

    if (!list.children.length) {
        const li = document.createElement("li");
        li.textContent =
            "No crop-specific dataset comparisons were available for this prediction.";
        list.appendChild(li);
    }
}


$("loadTrendsBtn").addEventListener("click", loadPredictionTrends);


async function loadPredictionTrends() {
    if (!selectedLocation) return;

    $("trendsStatus").textContent =
        `Loading saved trends for ${selectedLocation.name}...`;
    $("loadTrendsBtn").disabled = true;

    try {
        const params = new URLSearchParams({ location: selectedLocation.name });
        const response = await fetch(`/prediction-trends?${params}`);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Could not load trends.");
        }

        window.latestTrendData = data;
        const points = data.points || [];

        if (!points.length) {
            $("trendChartPanel").hidden = true;
            $("trendsStatus").textContent =
                "No saved prediction inputs are available for this location yet.";
            return;
        }

        drawAverageTrendChart(points, selectedLocation.name);
        $("trendChartPanel").hidden = false;
        $("trendsStatus").textContent =
            `Average scores from ${points.length} saved prediction date(s).` +
            (data.skipped_records
                ? ` ${data.skipped_records} incomplete record(s) skipped.`
                : "");
    } catch (error) {
        $("trendChartPanel").hidden = true;
        $("trendsStatus").textContent = `Trend error: ${error.message}`;
        console.error("Trend error:", error);
    } finally {
        $("loadTrendsBtn").disabled = false;
    }
}


function drawAverageTrendChart(points, locationName) {
    const svg = $("trendChart");
    const ns = "http://www.w3.org/2000/svg";
    const height = 470;
    const margin = { top: 42, right: 35, bottom: 130, left: 58 };
    const slot = 66;
    const totals = new Map();
    const counts = new Map();

    points.forEach(point => {
        Object.entries(point.scores || {}).forEach(([crop, raw]) => {
            const score = Number(raw);
            if (!Number.isFinite(score)) return;
            totals.set(crop, (totals.get(crop) || 0) + score);
            counts.set(crop, (counts.get(crop) || 0) + 1);
        });
    });

    const averages = [...totals.entries()]
        .map(([crop, total]) => ({ crop, score: total / counts.get(crop) }))
        .sort((a, b) => b.score - a.score);
    // Select only the top 5 crops by average probability
    const topFive = averages.slice(0, 5);

    if (!averages.length) {
        $("trendsStatus").textContent = "No suitability scores were returned.";
        $("trendChartPanel").hidden = true;
        return;
    }

    const width = Math.max(
        800,
        margin.left + margin.right + topFive.length * slot
    );
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const baseY = margin.top + plotHeight;
    const palette = [
        "#237a3b", "#e58f00", "#2878b5", "#c54747", "#845ec2",
        "#008f95", "#d45087", "#6c8e2f", "#ba6a36", "#52616b",
        "#a44a3f", "#386cb0", "#f0a202", "#7a5195", "#ef5675",
        "#003f5c", "#bc5090", "#ffa600", "#5f9e8f", "#9c755f",
        "#59a14f", "#edc948", "#af7aa1", "#76b7b2"
    ];

    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("width", width);
    svg.setAttribute("height", height);
    svg.style.width = `${width}px`;
    svg.style.maxWidth = "none";
    $("trendChartTitle").textContent = `Average crop suitability — ${locationName}`;

    function add(tag, attrs, value) {
        const node = document.createElementNS(ns, tag);
        Object.entries(attrs).forEach(([key, val]) => node.setAttribute(key, val));
        if (value !== undefined) node.textContent = value;
        svg.appendChild(node);
        return node;
    }

    [0, 25, 50, 75, 100].forEach(percent => {
        const y = margin.top + plotHeight * (1 - percent / 100);
        add("line", {
            x1: margin.left, y1: y,
            x2: width - margin.right, y2: y,
            stroke: "#e4ebe4", "stroke-width": 1
        });
        add("text", {
            x: margin.left - 9, y: y + 4,
            "text-anchor": "end", fill: "#718071", "font-size": 11
        }, `${percent}%`);
    });

    topFive.forEach((item, index) => {
        const groupWidth = plotWidth / topFive.length;
        const center = margin.left + index * groupWidth + groupWidth / 2;
        const percent = Math.max(0, Math.min(100, item.score * 100));
        const barHeight = plotHeight * percent / 100;
        const barWidth = Math.min(40, slot * 0.62);
        const x = center - barWidth / 2;
        const y = baseY - barHeight;

        const bar = add("rect", {
            x, y, width: barWidth, height: Math.max(barHeight, 1),
            rx: 7, fill: palette[index % palette.length]
        });

        const title = document.createElementNS(ns, "title");
        title.textContent =
            `${item.crop}: ${percent.toFixed(1)}% average across ${points.length} saved dates`;
        bar.appendChild(title);

        add("text", {
            x: center, y: Math.max(margin.top - 4, y - 7),
            "text-anchor": "middle", fill: "#405140",
            "font-size": 10, "font-weight": 700
        }, `${percent.toFixed(1)}%`);

        add("text", {
            x: center + 3, y: baseY + 16,
            transform: `rotate(-45 ${center + 3} ${baseY + 16})`,
            "text-anchor": "end", fill: "#536253", "font-size": 10
        }, item.crop);
    });

    $("trendLegend").textContent =
        `Top 5 crops ranked by average model probability across ${points.length} saved date(s).`;
}


function loadPredictionHistory() {
    if (!selectedLocation) {
        $("historyPageStatus").textContent = "Select a location first.";
        return Promise.resolve([]);
    }

    $("viewHistoryBtn").disabled = true;
    $("historyPageStatus").textContent = "Loading prediction history...";

    const params = new URLSearchParams({
        location: selectedLocation.name,
        limit: "5000"
    });

    return fetch(`/prediction-history?${params}`)
        .then(async response => {
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "History could not be loaded.");
            }

            window.predictionHistory = data.records || [];
            renderHistory(window.predictionHistory);
            $("historyResults").hidden = !window.predictionHistory.length;
            $("historyPageStatus").textContent = window.predictionHistory.length
                ? `Showing ${window.predictionHistory.length} prediction(s) for ${selectedLocation.name}.`
                : `No saved predictions found for ${selectedLocation.name}.`;
            return window.predictionHistory;
        })
        .catch(error => {
            $("historyPageStatus").textContent = `History error: ${error.message}`;
            throw error;
        })
        .finally(() => {
            $("viewHistoryBtn").disabled = false;
        });
}


$("viewHistoryBtn").addEventListener("click", () => {
    loadPredictionHistory().catch(() => { });
});


function renderHistory(records) {
    const body = $("historyTableBody");
    body.replaceChildren();

    records.forEach(record => {
        const row = document.createElement("tr");
        [
            record.prediction_date,
            record.season,
            record.nitrogen,
            record.phosphorus,
            record.potassium,
            record.ph,
            record.temperature,
            record.humidity,
            record.rainfall,
            record.predicted_crop
        ].forEach(value => {
            const cell = document.createElement("td");
            cell.textContent =
                value === null || value === undefined ? "—" : String(value);
            row.appendChild(cell);
        });
        body.appendChild(row);
    });
}


$("historySearch").addEventListener("input", function () {
    const query = this.value.trim().toLowerCase();

    [...$("historyTableBody").rows].forEach(row => {
        row.hidden = !row.textContent.toLowerCase().includes(query);
    });
});


$("downloadReportBtn").addEventListener("click", downloadPdfReport);


async function downloadPdfReport() {
    const status = $("reportStatus");

    if (!selectedLocation) {
        status.textContent = "Select a location before downloading the report.";
        return;
    }

    $("downloadReportBtn").disabled = true;
    status.textContent = "Preparing PDF report...";

    try {
        const history = await loadPredictionHistory();
        const points = window.latestTrendData?.points || [];
        const totals = new Map();
        const counts = new Map();

        points.forEach(point => {
            Object.entries(point.scores || {}).forEach(([crop, raw]) => {
                const score = Number(raw);
                if (!Number.isFinite(score)) return;
                totals.set(crop, (totals.get(crop) || 0) + score);
                counts.set(crop, (counts.get(crop) || 0) + 1);
            });
        });

        const averages = [...totals.entries()]
            .map(([crop, total]) => ({ crop, score: total / counts.get(crop) }))
            .sort((a, b) => b.score - a.score)
            .slice(0, 5);

        const payload = {
            location: selectedLocation.name,
            generated_at: new Date().toLocaleString(),
            historical_weather: window.weatherData || {},
            current_weather: window.forecastData?.current || {},
            forecast: window.forecastData?.daily || [],
            soil: window.lastPrediction?.payload || {},
            recommendations: window.lastPrediction?.recommendations || [],
            explanations: window.lastPrediction?.explanations || [],
            climate_risks: window.climateRiskMessages || [],
            average_scores: averages,
            history
        };

        const response = await fetch("/download-report", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const errorText = await response.text();

            let message = "PDF report could not be generated.";

            try {
                const errorData = JSON.parse(errorText);
                message = errorData.error || message;
            } catch {
                message = errorText || message;
            }

            throw new Error(message);
        }

        const blob = await response.blob();

        // Verify that the server returned a PDF
        if (!blob.type.includes("pdf")) {
            throw new Error("Server did not return a valid PDF file.");
        }

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        const safeName = selectedLocation.name
            .replace(/[^a-z0-9-_]+/gi, "_");

        link.href = url;
        link.download = `AgriSage_Report_${safeName}.pdf`;

        document.body.appendChild(link);
        link.click();
        link.remove();

        // Allow the browser time to process the download
        setTimeout(() => {
            URL.revokeObjectURL(url);
        }, 1000);

        status.textContent = "PDF report download started.";
    } catch (error) {
        status.textContent = `Report error: ${error.message}`;
    } finally {
        $("downloadReportBtn").disabled = false;
    }
}
function drawForecastChart(days) {
    const svg = document.getElementById("forecastChart");
    if (!svg) return;

    const ns = "http://www.w3.org/2000/svg";
    const width = 900;
    const height = 340;
    const margin = { top: 25, right: 30, bottom: 55, left: 50 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const validDays = (days || []).slice(0, 7);

    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);

    if (!validDays.length) return;

    const temps = validDays.flatMap(day => [
        Number(day.temperature_min),
        Number(day.temperature_max)
    ]).filter(Number.isFinite);

    const minTemp = Math.floor(Math.min(...temps) / 5) * 5;
    const maxTemp = Math.ceil(Math.max(...temps) / 5) * 5;
    const tempRange = Math.max(5, maxTemp - minTemp);
    const maxRain = Math.max(
        10,
        ...validDays.map(day => Number(day.precipitation) || 0)
    );

    function add(tag, attrs, text) {
        const node = document.createElementNS(ns, tag);
        Object.entries(attrs).forEach(([key, value]) =>
            node.setAttribute(key, value)
        );
        if (text !== undefined) node.textContent = text;
        svg.appendChild(node);
        return node;
    }

    const yTemp = value =>
        margin.top + ((maxTemp - value) / tempRange) * plotHeight;

    const slotWidth = plotWidth / validDays.length;
    const pointsHigh = [];
    const pointsLow = [];

    [0, 0.25, 0.5, 0.75, 1].forEach(fraction => {
        const y = margin.top + plotHeight * fraction;
        const value = Math.round(maxTemp - tempRange * fraction);

        add("line", {
            x1: margin.left,
            y1: y,
            x2: width - margin.right,
            y2: y,
            stroke: "#e2eae1",
            "stroke-width": 1
        });

        add("text", {
            x: margin.left - 9,
            y: y + 4,
            fill: "#718071",
            "font-size": 11,
            "text-anchor": "end"
        }, `${value}°`);
    });

    validDays.forEach((day, index) => {
        const centerX = margin.left + slotWidth * (index + 0.5);
        const high = Number(day.temperature_max);
        const low = Number(day.temperature_min);
        const rain = Math.max(0, Number(day.precipitation) || 0);
        const barHeight = (rain / maxRain) * (plotHeight * 0.38);

        if (Number.isFinite(high)) pointsHigh.push([centerX, yTemp(high)]);
        if (Number.isFinite(low)) pointsLow.push([centerX, yTemp(low)]);

        add("rect", {
            x: centerX - 10,
            y: margin.top + plotHeight - barHeight,
            width: 20,
            height: barHeight,
            rx: 5,
            fill: "#45a66b",
            opacity: 0.45
        });

        const dateParts = String(day.date || "").split("-").map(Number);
        const date = dateParts.length === 3
            ? new Date(dateParts[0], dateParts[1] - 1, dateParts[2], 12)
            : null;
        const label = date
            ? date.toLocaleDateString([], { weekday: "short" })
            : `Day ${index + 1}`;

        add("text", {
            x: centerX,
            y: height - 22,
            fill: "#718071",
            "font-size": 11,
            "text-anchor": "middle"
        }, label);

        add("text", {
            x: centerX,
            y: margin.top + plotHeight - barHeight - 5,
            fill: "#278342",
            "font-size": 9,
            "text-anchor": "middle"
        }, `${rain}mm`);
    });

    function drawLine(points, color) {
        if (!points.length) return;

        add("polyline", {
            points: points.map(point => point.join(",")).join(" "),
            fill: "none",
            stroke: color,
            "stroke-width": 3,
            "stroke-linecap": "round",
            "stroke-linejoin": "round"
        });

        points.forEach(([x, y]) => {
            add("circle", {
                cx: x,
                cy: y,
                r: 4,
                fill: color,
                stroke: "#fff",
                "stroke-width": 2
            });
        });
    }

    drawLine(pointsHigh, "#e45c4f");
    drawLine(pointsLow, "#3985c6");
}