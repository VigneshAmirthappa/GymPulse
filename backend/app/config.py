from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings. Each field is read from an environment variable of the same
    name (case-insensitive) or from a .env file; the value here is the fallback."""

    app_name: str = "GymPulse API"
    database_url: str = "postgresql+psycopg://gympulse:gympulse@localhost:5432/gympulse"

    # Login tokens (JWT). The secret signs every token, so nobody can fake one.
    # Set your own long random JWT_SECRET in .env; this fallback is for development only.
    jwt_secret: str = "dev-only-secret-change-me-in-the-env-file"
    jwt_algorithm: str = "HS256"
    # How long a login lasts before you must log in again: 8 hours (one work shift).
    access_token_minutes: int = 8 * 60

    # Google sign-in, only for the live site (see app/auth/google.py). Empty = off: log in with a password.
    # Looks like /projects/PROJECT_NUMBER/locations/REGION/services/SERVICE_NAME
    iap_audience: str = ""
    # The Google email of the owner. Set it on Google Cloud, never here: this code is public.
    owner_email: str = ""
    # The GymPulse accounts that the owner and all other visitors use
    admin_account: str = "admin@gympulse.example"
    visitor_account: str = "manager.annanagar@gympulse.example"

    # Where the trained churn model is saved (a joblib file). In Docker this
    # folder is a volume, so the model survives rebuilds.
    churn_model_path: str = "ml_models/churn_model.joblib"

    # Where the latest revenue forecast is saved (a JSON file), in the same volume.
    forecast_path: str = "ml_models/revenue_forecast.json"

    # The folder where ChromaDB keeps the searchable gym rules. Also a volume in Docker.
    chroma_path: str = "chroma_db"

    # The AI that writes the rule answers: OpenAI, or any service that works the same way.
    # Put your key in .env, never in the code.
    llm_model: str = "gpt-6-luna"
    # How long the AI thinks before it answers. gpt-6-luna can only use our tools with "none".
    # Leave it empty for a model that does not know this setting.
    llm_reasoning_effort: str = "none"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    # Turns the rules and the questions into numbers for the search. After a change: upload the PDF again.
    embedding_model: str = "text-embedding-3-small"

    # Where the assistant finds the gym's tools: the MCP server inside this same API.
    mcp_url: str = "http://localhost:8000/mcp"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()


# For reference: roughly what the class above would look like WITHOUT BaseSettings.
# You would have to read env vars, load .env, and check types by hand:
#
# import os
# from dotenv import load_dotenv  # needs the python-dotenv package
#
# load_dotenv(".env")  # copy values from .env into the environment
#
#
# class Settings:
#     def __init__(self):
#         self.app_name: str = os.getenv("APP_NAME", "GymPulse API")
#         self.database_url: str = os.getenv(
#             "DATABASE_URL",
#             "postgresql+psycopg://gympulse:gympulse@localhost:5432/gympulse",
#         )
#         # No automatic type checking: os.getenv always returns a string,
#         # so an int field would need int(os.getenv("PORT", "8000")) by hand.
#
#
# settings = Settings()
