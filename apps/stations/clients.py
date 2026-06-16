import json
import logging
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

from apps.stations.dtos import GeocodeResult

logger = logging.getLogger("apps.stations.geocoding")

GOOGLE_GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
GOOGLE_RETRYABLE_STATUSES = {
    "OVER_DAILY_LIMIT",
    "OVER_QUERY_LIMIT",
    "UNKNOWN_ERROR",
}


class GoogleGeocoderClient:
    provider_name = "Google Maps"

    def __init__(self, api_key=None, timeout=10):
        self.api_key = api_key or settings.GOOGLE_MAPS_API_KEY
        self.timeout = timeout
        if not self.api_key:
            raise ValueError(
                "GOOGLE_MAPS_API_KEY is required for Google geocoding"
            )

    def geocode(self, station):
        queries = [
            self._build_query(
                station.name,
                station.address,
                station.city,
                station.state,
            ),
            self._build_query(
                station.address,
                station.city,
                station.state,
            ),
        ]
        station_id = getattr(
            station,
            "pk",
            getattr(station, "opis_truckstop_id", "unknown"),
        )
        return self._geocode_queries(queries, station_id)

    def geocode_location(self, location):
        return self._geocode_queries(
            [self._build_query(location)],
            "request-location",
        )

    def _geocode_queries(self, queries, station_id):
        try:
            for attempt, query in enumerate(dict.fromkeys(queries), start=1):
                logger.info(
                    "Geocoder HTTP request provider=%s opis_id=%s "
                    "attempt=%d query=%r",
                    self.provider_name,
                    station_id,
                    attempt,
                    query,
                )
                result = self._search(query, station_id, attempt)
                if result is not None:
                    return result
        except HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                return GeocodeResult(
                    error="Google Maps geocoding temporarily unavailable",
                    quota_exceeded=True,
                )
            if exc.code in {400, 401, 403}:
                return GeocodeResult(
                    error=f"Google Maps rejected the request (HTTP {exc.code})",
                    fatal_error=True,
                )
            return GeocodeResult(error=f"Geocoder returned HTTP {exc.code}")
        except (TimeoutError, socket.timeout):
            return GeocodeResult(error="Geocoder request timed out")
        except (URLError, OSError):
            return GeocodeResult(error="Geocoder request failed")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return GeocodeResult(error="Invalid response from geocoder")

        return GeocodeResult(error="No geocoding result found")

    def _search(self, query, station_id, attempt):
        params = urlencode(
            {
                "address": query,
                "components": "country:US",
                "key": self.api_key,
            }
        )
        request = Request(
            f"{GOOGLE_GEOCODE_URL}?{params}",
            headers={
                "Accept": "application/json",
                "User-Agent": "spotter-fuel-route/1.0",
            },
        )

        with urlopen(request, timeout=self.timeout) as response:
            http_status = getattr(response, "status", 200)
            payload = json.load(response)

        api_status = payload.get("status")
        results = payload.get("results") or []
        logger.info(
            "Geocoder HTTP response provider=google opis_id=%s attempt=%d "
            "http_status=%s api_status=%s result_found=%s",
            station_id,
            attempt,
            http_status,
            api_status,
            bool(results),
        )

        if api_status == "ZERO_RESULTS":
            return None
        if api_status in GOOGLE_RETRYABLE_STATUSES:
            return GeocodeResult(
                error=payload.get("error_message")
                or f"Google Maps geocoding returned {api_status}",
                quota_exceeded=True,
            )
        if api_status == "REQUEST_DENIED":
            return GeocodeResult(
                error=payload.get("error_message")
                or "Google Maps rejected the geocoding request",
                fatal_error=True,
            )
        if api_status != "OK":
            return GeocodeResult(
                error=payload.get("error_message")
                or f"Google Maps geocoding returned {api_status or 'UNKNOWN'}"
            )

        location = results[0]["geometry"]["location"]
        latitude = float(location["lat"])
        longitude = float(location["lng"])
        if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            raise ValueError("Coordinates are outside valid bounds")

        return GeocodeResult(latitude=latitude, longitude=longitude)

    @staticmethod
    def _build_query(*parts):
        cleaned_parts = [
            str(part).strip()
            for part in parts
            if part is not None and str(part).strip()
        ]
        return ", ".join([*cleaned_parts, "USA"])
