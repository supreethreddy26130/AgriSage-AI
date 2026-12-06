
import joblib
import pandas as pd

# Load the trained Random Forest model
model = joblib.load("backend/model/random_forest_model.pkl")

# Load the feature names
feature_names = joblib.load("backend/model/feature_names.pkl")

print("Model loaded successfully!")
print("Features:", feature_names)

# Sample input values for testing
sample_input = {
    "N": 90,
    "P": 42,
    "K": 43,
    "temperature": 20.8,
    "humidity": 82.0,
    "ph": 6.5,
    "rainfall": 202.9
}

# Arrange input values in the correct feature order
input_data = pd.DataFrame(
    [sample_input],
    columns=feature_names
)

# Predict the crop
predicted_crop = model.predict(input_data)

print("Recommended crop:", predicted_crop[0])
