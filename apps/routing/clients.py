import json
import socket
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

from apps.common.exceptions import ExternalServiceError, RouteNotFoundError
from apps.routing.dtos import Coordinates, RouteResult

OPENROUTESERVICE_DIRECTIONS_URL = (
    "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
)
METERS_PER_MILE = 1609.344


class OpenRouteServiceClient:
    def __init__(self, api_key=None, timeout=15):
        self.api_key = api_key or settings.OPENROUTESERVICE_API_KEY
        self.timeout = timeout

    def get_route(self, start, finish):
        body = json.dumps(
            {
                "coordinates": [
                    [start.longitude, start.latitude],
                    [finish.longitude, finish.latitude],
                ],
            }
        ).encode("utf-8")
        request = Request(
            OPENROUTESERVICE_DIRECTIONS_URL,
            data=body,
            method="POST",
            headers={
                "Authorization": self.api_key,
                "Accept": "application/geo+json",
                "Content-Type": "application/json",
                "User-Agent": "spotter-fuel-route/1.0",
            },
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.load(response)
        except (TimeoutError, socket.timeout) as exc:
            raise ExternalServiceError("Routing request timed out") from exc
        except HTTPError as exc:
            raise ExternalServiceError(
                f"Routing service returned HTTP {exc.code}"
            ) from exc
        except (URLError, OSError) as exc:
            raise ExternalServiceError("Routing service request failed") from exc
        except json.JSONDecodeError as exc:
            raise ExternalServiceError(
                "Routing service returned invalid JSON"
            ) from exc

        try:
            feature = payload["features"][0]
            distance_meters = float(feature["properties"]["summary"]["distance"])
            geometry = feature["geometry"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RouteNotFoundError("Routing service returned no usable route") from exc

        return RouteResult(
            distance_miles=distance_meters / METERS_PER_MILE,
            geometry=geometry,
        )
