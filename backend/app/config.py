from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./twiggy_genie.db"
    jwt_secret: str = "local-development-secret-change-me"
    jwt_expire_minutes: int = 720
    frontend_origin: str = "http://localhost:3000"
    high_value_limit_paise: int = 200_000
    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    mcp_base_url: str = "http://localhost:8000/mcp"
    mcp_allowed_hosts: str = "localhost:8000,127.0.0.1:8000"
    seed_demo_catalog: bool = True


settings = Settings()
