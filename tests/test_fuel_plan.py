from decimal import Decimal

from apps.common.exceptions import NoReachableFuelStopError
from apps.fuel_planner.dtos import FuelPlanResult
from apps.fuel_planner.optimizer import GreedyFuelOptimizer
from apps.fuel_planner.services import FuelPlanService
from apps.routing.dtos import RouteResult
from apps.stations.dtos import StationCandidate


class MemoryCache:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, timeout):
        self.values[key] = value


def candidate(opis_id, mile_marker, price):
    return StationCandidate(
        opis_truckstop_id=opis_id,
        name=f"Station {opis_id}",
        address="I-44, EXIT 283 & US-69",
        city="Big Cabin",
        state="OK",
        latitude=36.53,
        longitude=-95.22,
        retail_price=Decimal(price),
        mile_marker=mile_marker,
    )


def test_fuel_plan_composes_route_stations_and_optimizer():
    class FakeRoutingService:
        def __init__(self):
            self.calls = []

        def plan_route(self, start, finish):
            self.calls.append((start, finish))
            return RouteResult(
                distance_miles=925.4,
                geometry={
                    "type": "LineString",
                    "coordinates": [[-87.62, 41.87], [-96.79, 32.77]],
                },
            )

    class FakeStationService:
        def __init__(self):
            self.calls = []

        def find_nearby(self, geometry, distance):
            self.calls.append((geometry, distance))
            return [
                candidate("12345", 400, "4.000"),
                candidate("20500", 700, "3.000"),
            ]

    routing_service = FakeRoutingService()
    station_service = FakeStationService()
    service = FuelPlanService(
        routing_service,
        station_service,
        GreedyFuelOptimizer(),
        route_cache=MemoryCache(),
    )

    result = service.create_plan("Chicago, IL", "Dallas, TX")

    assert routing_service.calls == [("Chicago, IL", "Dallas, TX")]
    assert len(station_service.calls) == 1
    assert result.route_distance_miles == 925.4
    assert result.total_gallons_needed == Decimal("92.54")
    assert result.total_fuel_cost == Decimal("147.62")
    assert [stop["opis_truckstop_id"] for stop in result.fuel_stops] == [
        "12345",
        "20500",
    ]
    assert result.fuel_stops[0] == {
        "opis_truckstop_id": "12345",
        "name": "Station 12345",
        "address": "I-44, EXIT 283 & US-69",
        "city": "Big Cabin",
        "state": "OK",
        "latitude": 36.53,
        "longitude": -95.22,
        "mile_marker": 400.0,
        "price_per_gallon": 4.0,
        "gallons_bought": 20.0,
        "cost": 80.0,
    }
    assert result.fuel_stop_markers[0]["opis_truckstop_id"] == "12345"


def test_fuel_plan_uses_cached_route_after_one_cache_miss():
    class FakeRoutingService:
        def __init__(self):
            self.call_count = 0

        def plan_route(self, start, finish):
            self.call_count += 1
            return RouteResult(
                distance_miles=400,
                geometry={"type": "LineString", "coordinates": []},
            )

    class FakeStationService:
        def find_nearby(self, geometry, distance):
            return []

    routing_service = FakeRoutingService()
    service = FuelPlanService(
        routing_service,
        FakeStationService(),
        GreedyFuelOptimizer(),
        route_cache=MemoryCache(),
    )

    service.create_plan(" Chicago, IL ", "Dallas, TX")
    service.create_plan("chicago, il", "  dallas, tx ")

    assert routing_service.call_count == 1


def test_fuel_plan_endpoint_returns_required_shape(client, monkeypatch):
    result = FuelPlanResult(
        route_distance_miles=925.4,
        total_gallons_needed=Decimal("92.54"),
        total_fuel_cost=Decimal("151.37"),
        fuel_stops=[
            {
                "opis_truckstop_id": "12345",
                "name": "Example Truck Stop",
                "address": "I-44, EXIT 283 & US-69",
                "city": "Big Cabin",
                "state": "OK",
                "latitude": 36.53,
                "longitude": -95.22,
                "mile_marker": 485.3,
                "price_per_gallon": 3.121,
                "gallons_bought": 48.5,
                "cost": 151.37,
            }
        ],
        route_geojson={"type": "LineString", "coordinates": []},
        fuel_stop_markers=[
            {
                "opis_truckstop_id": "12345",
                "latitude": 36.53,
                "longitude": -95.22,
                "mile_marker": 485.3,
            }
        ],
    )

    class FakeFuelPlanService:
        def create_plan(self, start, finish):
            assert start == "Chicago, IL"
            assert finish == "Dallas, TX"
            return result

    monkeypatch.setattr(
        "apps.fuel_planner.views.get_fuel_plan_service",
        lambda: FakeFuelPlanService(),
    )

    response = client.post(
        "/api/v1/fuel-plan",
        {"start": "Chicago, IL", "finish": "Dallas, TX"},
        content_type="application/json",
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["route_distance_miles"] == 925.4
    assert payload["total_gallons_needed"] == 92.54
    assert payload["total_fuel_cost"] == 151.37
    assert payload["fuel_stops"][0]["opis_truckstop_id"] == "12345"
    assert payload["map"]["route_geojson"]["type"] == "LineString"
    assert payload["map"]["fuel_stop_markers"][0]["opis_truckstop_id"] == "12345"


def test_fuel_plan_endpoint_returns_impossible_route_error(client, monkeypatch):
    class FakeFuelPlanService:
        def create_plan(self, start, finish):
            raise NoReachableFuelStopError()

    monkeypatch.setattr(
        "apps.fuel_planner.views.get_fuel_plan_service",
        lambda: FakeFuelPlanService(),
    )

    response = client.post(
        "/api/v1/fuel-plan",
        {"start": "Chicago, IL", "finish": "Dallas, TX"},
        content_type="application/json",
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": "NO_REACHABLE_FUEL_STOP",
        "message": (
            "No geocoded fuel station was found within 500 miles "
            "of the route segment."
        ),
    }
