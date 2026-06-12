from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфигурация коннектора. Значения берутся из переменных окружения / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # MAX
    max_phone: str
    work_dir: str = "data"
    session_name: str = "session.db"
    add_contact_before_send: bool = True

    # Наш REST
    api_token: str = "change-me"

    # Входящие → amoCRM
    amocrm_inbound_url: str = ""
    amocrm_inbound_token: str = ""
