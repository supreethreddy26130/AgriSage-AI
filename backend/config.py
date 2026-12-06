
import os
from pathlib import Path
from urllib.parse import urlsplit, unquote

from dotenv import load_dotenv
import certifi

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Load local .env file when running on your computer.
# Render environment variables will take priority.
load_dotenv(PROJECT_ROOT / ".env", override=False)


class Config:

    SECRET_KEY = os.getenv("SECRET_KEY")

    DEBUG = os.getenv(
        "FLASK_DEBUG", "False"
    ).lower() == "true"

    DATABASE_URL = os.getenv("DATABASE_URL")

    @classmethod
    def get_database_config(cls):

        if not cls.DATABASE_URL:
            raise RuntimeError("DATABASE_URL is missing.")

        url = urlsplit(cls.DATABASE_URL)

        if url.scheme not in ("mysql", "mysql+mysqlconnector"):
            raise RuntimeError(
                "DATABASE_URL must use mysql://"
            )

        if not url.hostname or not url.username or not url.password:
            raise RuntimeError(
                "Database username, password or host is missing."
            )

        database_name = unquote(url.path.lstrip("/"))

        if not database_name:
            raise RuntimeError(
                "Database name is missing from DATABASE_URL."
            )

        return {
            "host": url.hostname,
            "port": url.port or 4000,
            "user": unquote(url.username),
            "password": unquote(url.password),
            "database": database_name,

            "connection_timeout": 20,
            "charset": "utf8mb4",

            # Secure TiDB Cloud SSL connection
            "ssl_ca": certifi.where(),
            "ssl_verify_cert": True,
            "ssl_verify_identity": True
        }


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
