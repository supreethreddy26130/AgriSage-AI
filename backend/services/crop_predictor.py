import os

import joblib
import numpy as np
import pandas as pd


PROJECT_FOLDER = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../")
)
MODEL_PATH = os.path.join(
    PROJECT_FOLDER, "backend", "model", "random_forest_model.pkl"
)
FEATURE_PATH = os.path.join(
    PROJECT_FOLDER, "backend", "model", "feature_names.pkl"
)
DATA_PATH = os.path.join(
    PROJECT_FOLDER, "data", "Crop_recommendation.csv"
)

crop_model = joblib.load(MODEL_PATH)
feature_names = joblib.load(FEATURE_PATH)
_training_data = None


def make_input(nitrogen, phosphorus, potassium,
               temperature, humidity, ph, rainfall):
    values = {
        "N": float(nitrogen),
        "P": float(phosphorus),
        "K": float(potassium),
        "temperature": float(temperature),
        "humidity": float(humidity),
        "ph": float(ph),
        "rainfall": float(rainfall),
    }
    return pd.DataFrame([values], columns=feature_names)


def predict_all_crop_scores(nitrogen, phosphorus, potassium,
                            temperature, humidity, ph, rainfall):
    data = make_input(
        nitrogen, phosphorus, potassium,
        temperature, humidity, ph, rainfall,
    )
    result = crop_model.predict_proba(data)

    if hasattr(result, "iloc"):
        probabilities = np.asarray(result.iloc[0], dtype=float).reshape(-1)
    else:
        result = np.asarray(result, dtype=float)
        probabilities = (
            result.reshape(-1)
            if result.ndim == 1
            else result[0].reshape(-1)
        )

    classes = np.asarray(crop_model.classes_).reshape(-1)

    if len(classes) != len(probabilities):
        raise RuntimeError("Model crop labels and scores do not match.")

    return {
        str(classes[index]): float(probabilities[index])
        for index in range(len(classes))
    }


def predict_top_crops(nitrogen, phosphorus, potassium,
                      temperature, humidity, ph, rainfall, limit=3):
    scores = predict_all_crop_scores(
        nitrogen, phosphorus, potassium,
        temperature, humidity, ph, rainfall,
    )
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    return [
        {"crop": crop, "score": score}
        for crop, score in ranked[:max(1, int(limit))]
    ]


def predict_crop(nitrogen, phosphorus, potassium,
                 temperature, humidity, ph, rainfall):
    return predict_top_crops(
        nitrogen, phosphorus, potassium,
        temperature, humidity, ph, rainfall,
        limit=1,
    )[0]["crop"]



def explain_crop_prediction(crop, values):
    """
    Generate agricultural-officer-friendly explanations
    using the crop's reference values in the project dataset.
    """
    global _training_data

    if _training_data is None:
        if not os.path.exists(DATA_PATH):
            return [
                "The crop reference dataset is unavailable. "
                "Please verify the dataset before making a decision."
            ]

        _training_data = pd.read_csv(DATA_PATH)

    crop_rows = _training_data[
        _training_data["label"].astype(str).str.strip().str.casefold()
        == str(crop).strip().casefold()
    ]

    if crop_rows.empty:
        return [f"No reference information is available for {crop}."]

    # Agricultural officer-friendly introduction
    insights = [
        f"Overall Assessment: The system ranked {crop} as "
        "the highest recommendation based on the supplied "
        "soil and weather measurements. This recommendation "
        "is based on similarities with crop examples in the "
        "project dataset."
    ]

    fields = [
        ("N", "nitrogen", "Nitrogen", ""),
        ("P", "phosphorus", "Phosphorus", ""),
        ("K", "potassium", "Potassium", ""),
        ("ph", "ph", "Soil pH", ""),
        ("temperature", "temperature", "Temperature", " °C"),
        ("humidity", "humidity", "Relative humidity", "%"),
        ("rainfall", "rainfall", "Rainfall", " mm"),
    ]

    for column, key, label, unit in fields:

        if column not in crop_rows.columns or key not in values:
            continue

        reference = pd.to_numeric(
            crop_rows[column], errors="coerce"
        ).dropna()

        if reference.empty:
            continue

        entered = float(values[key])

        # Central 50% range of the crop reference data
        lower = float(reference.quantile(0.25))
        upper = float(reference.quantile(0.75))

        if lower <= entered <= upper:
            status = "within the commonly observed range"

            explanation = (
                f"{label}: The supplied value is "
                f"{entered:.2f}{unit}. It falls within "
                f"the commonly observed range of "
                f"{lower:.2f} to {upper:.2f}{unit} "
                f"for {crop} in the project dataset."
            )

        elif entered < lower:
            status = "below the commonly observed range"

            explanation = (
                f"{label}: The supplied value is "
                f"{entered:.2f}{unit}, which is below "
                f"the commonly observed range of "
                f"{lower:.2f} to {upper:.2f}{unit} "
                f"for {crop}. This parameter requires "
                "further field assessment."
            )

        else:
            status = "above the commonly observed range"

            explanation = (
                f"{label}: The supplied value is "
                f"{entered:.2f}{unit}, which is above "
                f"the commonly observed range of "
                f"{lower:.2f} to {upper:.2f}{unit} "
                f"for {crop}. This parameter requires "
                "further field assessment."
            )

        insights.append(explanation)

    # Additional field assessment information
    insights.append(
        "Field Verification: Soil texture, drainage, "
        "salinity, irrigation availability and field "
        "conditions are not evaluated by the current "
        "prediction model. These should be checked "
        "before finalizing the crop recommendation."
    )

    insights.append(
        "Officer's Note: The reference ranges describe "
        "patterns in the project's training dataset. "
        "They are not fertilizer prescriptions, official "
        "agricultural thresholds or guaranteed yield results."
    )

    return insights

if __name__ == "__main__":
    print(predict_top_crops(
        nitrogen=90,
        phosphorus=42,
        potassium=43,
        temperature=20.8,
        humidity=82.0,
        ph=6.5,
        rainfall=202.9,
    ))