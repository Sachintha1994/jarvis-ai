import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings, get_settings
from app.main import create_app

STRONG = "a-long-enough-password"


def test_missing_password_is_reported_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError, match="postgres_password"):
        Settings(_env_file=None)


def test_application_does_not_start_without_required_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    get_settings.cache_clear()
    with pytest.raises(ValidationError, match="postgres_password"):
        create_app()


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        Settings(
            _env_file=None,
            app_env=Environment.PRODUCTION,
            debug=True,
            postgres_password=STRONG,
        )


def test_production_rejects_a_short_password_without_printing_it() -> None:
    with pytest.raises(ValidationError, match="at least 16 characters") as error:
        Settings(_env_file=None, app_env=Environment.PRODUCTION, postgres_password="hunter2")
    assert "hunter2" not in str(error.value)


def test_production_accepts_safe_settings() -> None:
    settings = Settings(
        _env_file=None,
        app_env=Environment.PRODUCTION,
        debug=False,
        postgres_password=STRONG,
        app_origin="https://jarvis.example",
    )
    assert settings.is_production


def test_production_needs_https() -> None:
    with pytest.raises(ValidationError, match="APP_ORIGIN must start with https"):
        Settings(_env_file=None, app_env=Environment.PRODUCTION, postgres_password=STRONG)


def test_password_with_special_characters_survives_and_stays_hidden() -> None:
    password = "p@ss/w:rd#%"
    settings = Settings(_env_file=None, postgres_password=password)
    assert settings.database_url.password == password
    assert password not in repr(settings)
    assert password not in str(settings.database_url)
