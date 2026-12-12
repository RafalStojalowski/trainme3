from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="")

    environment: str = "development"

    # Jedyny origin (albo kilka po przecinku), z którego API przyjmuje żądania - patrz app/request_guard.py.
    frontend_origin: str = "http://localhost:5173"

    session_cookie_name: str = "session_id"
    session_ttl_minutes: int = 60 * 24 * 7  # 7 dni, odświeżane przy każdym użyciu
    session_cookie_secure: bool | None = None
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_cookie_domain: str | None = None

    # Adresy e-mail (po przecinku) kont, które mają rolę administratora. Konto dostaje ją
    # przy rejestracji albo - jeśli już istnieje - przy starcie serwera.
    admin_emails: str = ""

    # Hasło stałego konta administratora systemu (SYSTEM_ADMIN_EMAIL w app/core/roles.py), min. 12 znaków.
    # Puste = konto nie jest zakładane przy starcie (adres i tak pozostaje zablokowany dla rejestracji).
    system_admin_password: str = ""

    # Katalog na nagrania rozmów (względem backend/). Worker głosowy zapisuje tu pliki,
    # API je odtwarza - oba procesy muszą widzieć ten sam dysk.
    recordings_dir: str = "recordings"

    # Asystent głosowy - puste wartości oznaczają "integracja jeszcze nie skonfigurowana";
    # panel działa wtedy normalnie, a worker głosowy odmawia startu z czytelnym komunikatem.
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_agent_name: str = "trainme-assistant"

    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"

    fish_audio_api_key: str = ""
    fish_audio_model: str = "s2.1-pro"
    # Głos używany, gdy asystent nie ma wybranego własnego.
    fish_audio_default_voice_id: str = ""
    # Głos „Wojciech” (identyfikator modelu głosu w Fish Audio) - jedyny dostępny głos asystenta,
    # w systemie i w wersji pokazowej. Puste = głos domyślny.
    demo_voice_id: str = ""

    soniox_api_key: str = ""

    @property
    def assistant_voice_id(self) -> str | None:
        return self.demo_voice_id or self.fish_audio_default_voice_id or None

    @property
    def is_development(self) -> bool:
        return self.environment.lower() == "development"

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def admin_email_list(self) -> list[str]:
        return [email.strip().lower() for email in self.admin_emails.split(",") if email.strip()]

    @property
    def livekit_configured(self) -> bool:
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)

    @model_validator(mode="after")
    def _normalize(self) -> "Settings":
        if self.session_cookie_secure is None:
            # Lokalnie serwer działa po HTTP, więc ciasteczko "Secure" nigdy by nie dotarło.
            self.session_cookie_secure = not self.is_development
        if not self.session_cookie_domain:
            self.session_cookie_domain = None
        return self


settings = Settings()
