import os
import base64
import binascii


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./automation.db")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")
APP_SECRET = os.getenv("APP_SECRET", "")
APP_TOTP_SECRET = os.getenv("APP_TOTP_SECRET", "")
APP_ENV = os.getenv("APP_ENV", "development")


def validate_config() -> None:
    if not APP_PASSWORD or not APP_SECRET:
        raise RuntimeError("APP_PASSWORD and APP_SECRET must be set")
    if len(APP_SECRET) < 32:
        raise RuntimeError("APP_SECRET must contain at least 32 characters")
    if APP_ENV == "production" and len(APP_PASSWORD) < 12:
        raise RuntimeError("APP_PASSWORD must contain at least 12 characters in production")
    if APP_ENV == "production" and not APP_TOTP_SECRET:
        raise RuntimeError("APP_TOTP_SECRET is required in production")
    if APP_TOTP_SECRET:
        normalized = APP_TOTP_SECRET.upper().replace(" ", "")
        try:
            secret = base64.b32decode(normalized + "=" * (-len(normalized) % 8))
        except (ValueError, binascii.Error):
            raise RuntimeError("APP_TOTP_SECRET must be base32") from None
        if len(secret) < 10:
            raise RuntimeError("APP_TOTP_SECRET must contain at least 10 bytes")
