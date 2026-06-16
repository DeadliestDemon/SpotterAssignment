import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("OPENROUTESERVICE_API_KEY", "test-api-key")
os.environ.setdefault("GOOGLE_MAPS_API_KEY", "test-google-maps-api-key")
os.environ.setdefault("DEBUG", "false")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key")

from .settings import *  # noqa: E402,F403

INSTALLED_APPS = [
    app
    for app in INSTALLED_APPS
    if app not in {"django.contrib.gis", "apps.stations"}
]

LOGGING["handlers"].pop("geocoding_file")
LOGGING["loggers"]["apps.stations.geocoding"]["handlers"] = ["console"]
