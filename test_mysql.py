
import mysql.connector

try:
    # Connect to the AgriSage database
    connection = mysql.connector.connect(
        host="localhost",
        user="root",
        password="Supreethreddy@26130",
        database="agrisage_db"
    )

    print("Connected to AgriSage database!")

    cursor = connection.cursor()

    # SQL query to create the prediction history table
    create_table_query = """
    CREATE TABLE IF NOT EXISTS prediction_history (
        id INT AUTO_INCREMENT PRIMARY KEY,
        location VARCHAR(255),
        soil_type VARCHAR(100),
        nitrogen FLOAT,
        phosphorus FLOAT,
        potassium FLOAT,
        temperature FLOAT,
        humidity FLOAT,
        rainfall FLOAT,
        predicted_crop VARCHAR(100),
        prediction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """

    cursor.execute(create_table_query)

    print("Prediction history table created successfully!")

    cursor.close()
    connection.close()

except mysql.connector.Error as error:
    print("Database error:", error)
