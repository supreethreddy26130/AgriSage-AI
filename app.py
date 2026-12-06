import math
from io import BytesIO

import requests
from flask import Flask, jsonify, request, send_file, send_from_directory
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)
from xml.sax.saxutils import escape

from backend.services.crop_predictor import (
    explain_crop_prediction,
    predict_all_crop_scores,
    predict_top_crops,
)
from backend.services.database import (
    get_prediction_history,
    save_prediction_history,
)
from backend.services.weather_service import (
    get_current_and_seven_day_forecast,
    get_historical_weather,
)


app = Flask(__name__)
location_details_cache = {}


@app.route("/")
def home():
    return send_from_directory("frontend", "index.html")


@app.route("/style.css")
def load_css():
    return send_from_directory("frontend", "style.css")


@app.route("/script.js")
def load_javascript():
    return send_from_directory("frontend", "script.js")



@app.route("/search-location")
def search_location():
    query = request.args.get("q", "").strip()
    if len(query) < 2:
        return jsonify({"suggestions": []})

    suggestions = []

    # First attempt: Photon location search
    try:
        response = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": query, "limit": 20, "lang": "en"},
            headers={"User-Agent": "AgriSageAI/1.0"},
            timeout=15,
        )
        response.raise_for_status()

        for feature in response.json().get("features", []):
            props = feature.get("properties", {})
            coords = feature.get("geometry", {}).get("coordinates", [])

            if len(coords) < 2:
                continue

            country = str(props.get("country", "")).lower()
            country_code = str(props.get("countrycode", "")).lower()

            if country != "india" and country_code != "in":
                continue

            name = props.get("name", "")
            place_type = str(props.get("type", "")).lower()
            osm_key = str(props.get("osm_key", "")).lower()

            if not name or place_type in {"street", "house", "postcode"}:
                continue
            if osm_key in {"highway", "building"}:
                continue

            suggestions.append({
                "name": name,
                "district": props.get("district", ""),
                "county": props.get("county", ""),
                "state": props.get("state", ""),
                "place_type": place_type,
                "latitude": coords[1],
                "longitude": coords[0],
            })

    except requests.exceptions.RequestException as error:
        print("Photon unavailable; trying Open-Meteo:", error)

    # Backup: Open-Meteo Geocoding
    if not suggestions:
        try:
            response = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={
                    "name": query,
                    "count": 20,
                    "language": "en",
                    "format": "json",
                    "countryCode": "IN",
                },
                timeout=15,
            )
            response.raise_for_status()

            for place in response.json().get("results", []):
                name = place.get("name", "")
                latitude = place.get("latitude")
                longitude = place.get("longitude")

                if not name or latitude is None or longitude is None:
                    continue

                suggestions.append({
                    "name": name,
                    "district": place.get("admin2", ""),
                    "county": place.get("admin3", ""),
                    "state": place.get("admin1", ""),
                    "place_type": place.get("feature_code", ""),
                    "latitude": latitude,
                    "longitude": longitude,
                })

        except requests.exceptions.RequestException as error:
            print("Open-Meteo location search error:", error)
            return jsonify({
                "error": "Location search is temporarily unavailable."
            }), 503

    suggestions.sort(
        key=lambda item: item["name"].lower() != query.lower()
    )

    return jsonify({"suggestions": suggestions})


@app.route("/location-details")
def location_details():
    try:
        latitude = float(request.args.get("lat", ""))
        longitude = float(request.args.get("lon", ""))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400

    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return jsonify({"error": "Invalid coordinates."}), 400

    key = (round(latitude, 4), round(longitude, 4))
    if key in location_details_cache:
        return jsonify(location_details_cache[key])

    try:
        response = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={
                "lat": latitude,
                "lon": longitude,
                "format": "jsonv2",
                "addressdetails": 1,
                "zoom": 13,
            },
            headers={"User-Agent": "AgriSageAI/1.0 (student project)"},
            timeout=15,
        )
        response.raise_for_status()
        address = response.json().get("address", {})

        details = {
            "district": address.get("state_district") or address.get("district", ""),
            "subdistrict": address.get("county") or address.get("municipality", ""),
            "state": address.get("state", ""),
            "village": (
                address.get("village")
                or address.get("town")
                or address.get("city")
                or address.get("hamlet")
                or ""
            ),
        }
        location_details_cache[key] = details
        return jsonify(details)

    except requests.exceptions.RequestException as error:
        print("Reverse geocoding error:", error)
        return jsonify({"error": "Unable to retrieve location details."}), 503


@app.route("/get-weather")
def get_weather():
    location = request.args.get("location", "").strip()
    season = request.args.get("season", "").strip().lower()

    try:
        latitude = float(request.args.get("lat", ""))
        longitude = float(request.args.get("lon", ""))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid coordinates are required."}), 400

    if not location or season not in {"kharif", "rabi"}:
        return jsonify({"error": "Location and a valid season are required."}), 400

    try:
        result = get_historical_weather(
            location, season, latitude, longitude
        )
        return jsonify(result)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except requests.exceptions.RequestException as error:
        print("Historical weather API error:", error)
        return jsonify({"error": "Unable to retrieve historical weather."}), 503
    except Exception as error:
        print("Historical weather error:", repr(error))
        return jsonify({"error": "Historical weather retrieval failed."}), 500


@app.route("/current-forecast")
def current_forecast():
    try:
        latitude = float(request.args.get("lat", ""))
        longitude = float(request.args.get("lon", ""))
        result = get_current_and_seven_day_forecast(latitude, longitude)
        return jsonify(result)
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error) or "Valid coordinates are required."}), 400
    except requests.exceptions.RequestException as error:
        print("Forecast API error:", error)
        return jsonify({"error": "Unable to retrieve the forecast."}), 503
    except Exception as error:
        print("Forecast error:", repr(error))
        return jsonify({"error": "Forecast retrieval failed."}), 500


def read_crop_values(payload):
    fields = (
        "nitrogen", "phosphorus", "potassium", "ph",
        "temperature", "humidity", "rainfall",
    )
    values = {field: float(payload[field]) for field in fields}

    if not all(math.isfinite(value) for value in values.values()):
        raise ValueError("All measurements must be finite numbers.")

    if min(values["nitrogen"], values["phosphorus"],
           values["potassium"], values["rainfall"]) < 0:
        raise ValueError("N, P, K and rainfall cannot be negative.")
    if not 0 <= values["ph"] <= 14:
        raise ValueError("Soil pH must be between 0 and 14.")
    if not 0 <= values["humidity"] <= 100:
        raise ValueError("Humidity must be between 0 and 100.")

    return values


def top_three_from_scores(scores):
    return [
        {"crop": crop, "score": score}
        for crop, score in sorted(
            scores.items(), key=lambda item: item[1], reverse=True
        )[:3]
    ]


@app.route("/predict-crop", methods=["POST"])
def predict_crop_route():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON request body is required."}), 400

    location = str(payload.get("location", "")).strip()
    season = str(payload.get("season", "")).strip().lower()
    source = str(payload.get("source", "Manual soil entry")).strip()

    if not location:
        return jsonify({"error": "Location is required."}), 400
    if season not in {"kharif", "rabi"}:
        return jsonify({"error": "Season must be Kharif or Rabi."}), 400

    try:
        values = read_crop_values(payload)
        recommendations = predict_top_crops(**values, limit=3)
        best_crop = recommendations[0]["crop"]
        explanations = explain_crop_prediction(best_crop, values)
    except (KeyError, TypeError, ValueError) as error:
        return jsonify({"error": str(error)}), 400
    except Exception as error:
        print("Prediction error:", repr(error))
        return jsonify({"error": "The crop model could not make a prediction."}), 500

    record = {
        "location": location,
        "season": season.capitalize(),
        "soil_type": "Not specified",
        "soil_source": source,
        **values,
        "predicted_crop": best_crop,
    }

    try:
        save_prediction_history(record)
        saved = True
        message = "Prediction saved to history."
    except Exception as error:
        print("Prediction history save error:", repr(error))
        saved = False
        message = "Prediction completed, but could not be saved to history."

    return jsonify({
        "crop": best_crop,
        "recommendations": recommendations,
        "explanations": explanations,
        "history_saved": saved,
        "message": message,
    })


@app.route("/prediction-history")
def prediction_history_route():
    location = request.args.get("location", "").strip()
    if not location:
        return jsonify({"error": "A location is required."}), 400

    try:
        limit = min(max(int(request.args.get("limit", "500")), 1), 5000)
        records = get_prediction_history(location, limit=limit)
        records.reverse()
        return jsonify({"location": location, "records": records})
    except Exception as error:
        print("History retrieval error:", repr(error))
        return jsonify({"error": "Could not retrieve prediction history."}), 503


@app.route("/prediction-trends")
def prediction_trends_route():
    location = request.args.get("location", "").strip()
    if not location:
        return jsonify({"error": "A location is required."}), 400

    try:
        records = get_prediction_history(location, limit=100)
        records.reverse()
        points = []
        skipped = 0

        for record in records:
            try:
                values = read_crop_values(record)
                scores = predict_all_crop_scores(**values)
                points.append({
                    "date": record.get("prediction_date", ""),
                    "season": record.get("season", ""),
                    "scores": scores,
                    "top_crops": top_three_from_scores(scores),
                })
            except Exception as error:
                skipped += 1
                print(
                    "Skipped trend record",
                    record.get("id", "unknown"),
                    repr(error),
                )

        return jsonify({
            "location": location,
            "points": points,
            "skipped_records": skipped,
        })
    except Exception as error:
        print("Trend retrieval error:", repr(error))
        return jsonify({"error": "Could not calculate crop trends."}), 503


@app.route("/download-report", methods=["POST"])
def download_report():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Report data is required."}), 400

    def text(value):
        return escape(str(value if value not in (None, "") else "—"))

    buffer = BytesIO()
    page_width, _ = landscape(A4)
    styles = getSampleStyleSheet()
    small = ParagraphStyle(
        "SmallCell",
        parent=styles["BodyText"],
        fontSize=7,
        leading=9,
    )
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=12 * mm,
        leftMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title="AgriSage AI Agricultural Report",
    )
    story = [
        Paragraph("AgriSage AI Agricultural Report", styles["Title"]),
        Paragraph(f"Location: {text(payload.get('location'))}", styles["Heading2"]),
        Paragraph(f"Generated: {text(payload.get('generated_at'))}", styles["Normal"]),
        Spacer(1, 10),
    ]

    def add_table(title, headings, rows, widths=None):
        story.append(Paragraph(escape(title), styles["Heading2"]))
        body = [[Paragraph(escape(str(item)), small) for item in headings]]
        body.extend([
            [Paragraph(text(item), small) for item in row]
            for row in (rows or [["No data available"]])
        ])
        table = LongTable(body, repeatRows=1, colWidths=widths)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#237a3b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9e3d8")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white, colors.HexColor("#f3f8f2")
            ]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([table, Spacer(1, 10)])

    historical = payload.get("historical_weather") or {}
    add_table("Historical Weather", ["Measure", "Value"], [
        ["Season", historical.get("season", "—")],
        ["Historical years", ", ".join(historical.get("years") or []) or "—"],
        ["Temperature", f"{historical.get('temperature', '—')} °C"],
        ["Humidity", f"{historical.get('humidity', '—')}%"],
        ["Rainfall", f"{historical.get('rainfall', '—')} mm"],
    ], [70 * mm, 190 * mm])

    current = payload.get("current_weather") or {}
    add_table("Current Weather", ["Measure", "Value"], [
        ["Temperature", f"{current.get('temperature', '—')} °C"],
        ["Feels like", f"{current.get('feels_like', '—')} °C"],
        ["Humidity", f"{current.get('humidity', '—')}%"],
        ["Wind", f"{current.get('wind_speed', '—')} km/h"],
        ["Precipitation", f"{current.get('precipitation', '—')} mm"],
    ], [70 * mm, 190 * mm])

    forecast_rows = [
        [
            day.get("date", "—"),
            f"{day.get('temperature_min', '—')}–{day.get('temperature_max', '—')} °C",
            f"{day.get('precipitation_probability', '—')}%",
            f"{day.get('precipitation', '—')} mm",
        ]
        for day in payload.get("forecast", [])
    ]
    add_table(
        "Seven-Day Forecast",
        ["Date", "Temperature range", "Rain chance", "Rainfall"],
        forecast_rows,
        [55 * mm, 65 * mm, 55 * mm, 55 * mm],
    )

    soil = payload.get("soil") or {}
    add_table("Soil Inputs", ["Nitrogen", "Phosphorus", "Potassium", "pH"], [[
        soil.get("nitrogen", "—"),
        soil.get("phosphorus", "—"),
        soil.get("potassium", "—"),
        soil.get("ph", "—"),
    ]], [55 * mm] * 4)

    add_table(
        "Top Crop Recommendations",
        ["Rank", "Crop", "Model score"],
        [
            [index + 1, item.get("crop", "—"),
             f"{float(item.get('score', 0)) * 100:.1f}%"]
            for index, item in enumerate(payload.get("recommendations", []))
        ],
        [30 * mm, 100 * mm, 70 * mm],
    )

    add_table(
        "Why the Top Crop Was Recommended",
        ["Input comparison with training data"],
        [[item] for item in payload.get("explanations", [])],
        [250 * mm],
    )

    add_table(
        "Climate Risk Alerts",
        ["Seven-day forecast observation"],
        [[item] for item in payload.get("climate_risks", [])],
        [250 * mm],
    )

    add_table(
        "Average Suitability Across Saved Dates",
        ["Crop", "Average score"],
        [
            [item.get("crop", "—"), f"{float(item.get('score', 0)) * 100:.1f}%"]
            for item in payload.get("average_scores", [])
        ],
        [100 * mm, 70 * mm],
    )

    history_rows = [
        [
            row.get("prediction_date", "—"),
            row.get("season", "—"),
            row.get("predicted_crop", "—"),
            row.get("nitrogen", "—"),
            row.get("phosphorus", "—"),
            row.get("potassium", "—"),
            row.get("ph", "—"),
            row.get("temperature", "—"),
            row.get("humidity", "—"),
            row.get("rainfall", "—"),
        ]
        for row in payload.get("history", [])
    ]
    add_table(
        "Prediction History",
        ["Date", "Season", "Crop", "N", "P", "K", "pH",
         "Temp", "Humidity", "Rain"],
        history_rows,
        [42 * mm, 24 * mm, 42 * mm, 19 * mm, 19 * mm, 19 * mm,
         19 * mm, 24 * mm, 25 * mm, 22 * mm],
    )

    story.append(Paragraph(
        "Crop scores are model estimates based on saved inputs. "
        "They do not represent measured crop production or yield.",
        styles["Italic"],
    ))

    doc.build(story)
    buffer.seek(0)

    filename = "".join(
        char if char.isalnum() or char in "-_" else "_"
        for char in str(payload.get("location", "location"))
    )
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"AgriSage_Report_{filename}.pdf",
        mimetype="application/pdf",
    )


if __name__ == "__main__":
    app.run(debug=True)