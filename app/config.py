from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "Smart ERP Account Master"
    debug: bool = False

    # Database — required, no default (set in .env or deployment env vars)
    database_url: str

    # JWT — must match all other backend apps so tokens are interoperable
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 480

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
