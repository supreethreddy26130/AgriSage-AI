
import mysql.connector

from backend.config import Config


def get_database_connection():
    """Connect to the online TiDB/MySQL database."""

    try:
        database_config = Config.get_database_config()

        connection = mysql.connector.connect(
            **database_config
        )

        print("Database connected successfully.")

        return connection

    except Exception as error:

        print("Database connection error:", repr(error))

        return None


def save_prediction_history(record):
    """Save crop prediction history."""

    connection = get_database_connection()

    if connection is None:
        raise RuntimeError(
            "Could not connect to the prediction history database."
        )

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS prediction_history (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location VARCHAR(255),
                season VARCHAR(20),
                soil_type VARCHAR(100),
                nitrogen FLOAT,
                phosphorus FLOAT,
                potassium FLOAT,
                ph FLOAT,
                soil_source VARCHAR(100),
                temperature FLOAT,
                humidity FLOAT,
                rainfall FLOAT,
                predicted_crop VARCHAR(100),
                prediction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute(
            "SHOW COLUMNS FROM prediction_history"
        )

        existing_columns = {
            row[0] for row in cursor.fetchall()
        }

        columns_to_add = {
            "season": "VARCHAR(20) NULL",
            "ph": "FLOAT NULL",
            "soil_source": "VARCHAR(100) NULL"
        }

        for column_name, column_type in columns_to_add.items():

            if column_name not in existing_columns:

                cursor.execute(
                    f"ALTER TABLE prediction_history "
                    f"ADD COLUMN {column_name} {column_type}"
                )

        cursor.execute("""
            INSERT INTO prediction_history (
                location,
                season,
                soil_type,
                nitrogen,
                phosphorus,
                potassium,
                ph,
                soil_source,
                temperature,
                humidity,
                rainfall,
                predicted_crop
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s
            )
        """, (
            record["location"],
            record["season"],
            record["soil_type"],
            record["nitrogen"],
            record["phosphorus"],
            record["potassium"],
            record["ph"],
            record["soil_source"],
            record["temperature"],
            record["humidity"],
            record["rainfall"],
            record["predicted_crop"]
        ))

        connection.commit()

        print("Prediction history saved successfully.")

    except Exception:
        connection.rollback()
        raise

    finally:

        if cursor is not None:
            cursor.close()

        connection.close()


def get_prediction_history(location, limit=50):
    """Retrieve prediction history for a location."""

    connection = get_database_connection()

    if connection is None:
        raise RuntimeError(
            "Could not connect to the prediction history database."
        )

    cursor = None

    try:

        cursor = connection.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                id,
                location,
                season,
                soil_type,
                nitrogen,
                phosphorus,
                potassium,
                ph,
                soil_source,
                temperature,
                humidity,
                rainfall,
                predicted_crop,
                prediction_date
            FROM prediction_history
            WHERE LOWER(location) = LOWER(%s)
            ORDER BY prediction_date DESC, id DESC
            LIMIT %s
        """, (location, limit))

        records = cursor.fetchall()

        for record in records:

            saved_date = record.get("prediction_date")

            if saved_date:
                record["prediction_date"] = (
                    saved_date.strftime("%Y-%m-%d %H:%M:%S")
                )

        return records

    finally:

        if cursor is not None:
            cursor.close()

        connection.close()
