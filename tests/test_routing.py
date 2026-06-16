import json
import socket

import pytest

from apps.common.exceptions import ExternalServiceError, InvalidLocationError
from apps.routing.clients import OpenRouteServiceClient
from apps.routing.dtos import Coordinates, RouteResult
from apps.routing.services import RoutingService
from apps.stations.dtos import GeocodeResult


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self.payload).encode()


def test_routing_client_makes_one_call_and_returns_geojson(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return FakeResponse(
            {
                "features": [
                    {
                        "properties": {
                            "summary": {"distance": 160934.4}
                        },
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [-87.6298, 41.8781],
                                [-96.7970, 32.7767],
                            ],
                        },
                    }
                ]
            }
        )

    monkeypatch.setattr("apps.routing.clients.urlopen", fake_urlopen)
    client = OpenRouteServiceClient(api_key="test-key", timeout=12)

    result = client.get_route(
        Coordinates(latitude=41.8781, longitude=-87.6298),
        Coordinates(latitude=32.7767, longitude=-96.7970),
    )

    assert len(requests) == 1
    request, timeout = requests[0]
    assert request.method == "POST"
    assert request.get_header("Authorization") == "test-key"
    assert timeout == 12
    assert json.loads(request.data) == {
        "coordinates": [
            [-87.6298, 41.8781],
            [-96.797, 32.7767],
        ]
    }
    assert result.distance_miles == pytest.approx(100)
    assert result.geometry["type"] == "LineString"


def test_routing_client_handles_timeout(monkeypatch):
    def fake_urlopen(request, timeout):
        raise socket.timeout()

    monkeypatch.setattr("apps.routing.clients.urlopen", fake_urlopen)

    with pytest.raises(ExternalServiceError, match="timed out"):
        OpenRouteServiceClient(api_key="test-key").get_route(
            Coordinates(latitude=41.8781, longitude=-87.6298),
            Coordinates(latitude=32.7767, longitude=-96.7970),
        )


def test_routing_service_geocodes_only_start_and_finish():
    class FakeGeocoder:
        def __init__(self):
            self.calls = []

        def geocode_location(self, location):
            self.calls.append(location)
            coordinates = {
                "Chicago, IL": (41.8781, -87.6298),
                "Dallas, TX": (32.7767, -96.7970),
            }[location]
            return GeocodeResult(
                latitude=coordinates[0],
                longitude=coordinates[1],
            )

    class FakeRoutingClient:
        def __init__(self):
            self.calls = []

        def get_route(self, start, finish):
            self.calls.append((start, finish))
            return RouteResult(
                distance_miles=925.4,
                geometry={"type": "LineString", "coordinates": []},
            )

    geocoder = FakeGeocoder()
    routing_client = FakeRoutingClient()

    result = RoutingService(geocoder, routing_client).plan_route(
        "Chicago, IL",
        "Dallas, TX",
    )

    assert geocoder.calls == ["Chicago, IL", "Dallas, TX"]
    assert len(routing_client.calls) == 1
    assert result.distance_miles == 925.4


def test_routing_service_rejects_invalid_location_without_routing():
    class FakeGeocoder:
        def __init__(self):
            self.calls = []

        def geocode_location(self, location):
            self.calls.append(location)
            return GeocodeResult(error="No result")

    class FakeRoutingClient:
        def get_route(self, start, finish):
            raise AssertionError("Routing must not run for invalid locations")

    geocoder = FakeGeocoder()

    with pytest.raises(InvalidLocationError, match="start"):
        RoutingService(geocoder, FakeRoutingClient()).plan_route(
            "Not a real place",
            "Dallas, TX",
        )

    assert geocoder.calls == ["Not a real place"]
