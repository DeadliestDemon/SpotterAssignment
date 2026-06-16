import importlib


def test_postgres_password_overrides_database_url_password(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgis://spotter:url-password@db:5432/spotter",
    )
    monkeypatch.setenv("POSTGRES_PASSWORD", "canonical-password")

    from config import settings

    reloaded_settings = importlib.reload(settings)

    assert reloaded_settings.DATABASES["default"]["PASSWORD"] == "canonical-password"
