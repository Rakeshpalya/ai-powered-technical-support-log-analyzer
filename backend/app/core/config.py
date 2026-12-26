from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./app.db"
    data_dir: str = "./data"
    secret_key: str = "change-this-in-development-to-a-random-secret-at-least-32-characters"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_provider: str = "gemini"
    gemini_model: str = "gemini-2.5-flash"
    frontend_url: str = "http://localhost:5173"
    environment: str = "development"
    upload_max_mb: int = 10
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)


settings = Settings()
