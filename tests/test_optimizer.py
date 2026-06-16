from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.common.exceptions import NoReachableFuelStopError
from apps.fuel_planner.optimizer import GreedyFuelOptimizer


def station(opis_id, mile_marker, price):
    return SimpleNamespace(
        opis_truckstop_id=opis_id,
        mile_marker=mile_marker,
        retail_price=Decimal(price),
        latitude=36.0,
        longitude=-95.0,
    )


def test_short_route_needs_no_fuel_stop():
    result = GreedyFuelOptimizer().optimize([], 500)

    assert result.fuel_stops == []
    assert result.total_fuel_cost == Decimal("0.00")


def test_optimizer_buys_enough_to_reach_a_cheaper_station():
    stations = [
        station("expensive", 400, "4.000"),
        station("cheaper", 700, "3.000"),
    ]

    result = GreedyFuelOptimizer().optimize(stations, 1200)

    assert [stop.opis_truckstop_id for stop in result.fuel_stops] == [
        "expensive",
        "cheaper",
    ]
    assert result.fuel_stops[0].gallons_bought == Decimal("20.000")
    assert result.fuel_stops[0].cost == Decimal("80.00")
    assert result.fuel_stops[1].gallons_bought == Decimal("50.000")
    assert result.fuel_stops[1].cost == Decimal("150.00")
    assert result.total_fuel_cost == Decimal("230.00")


def test_optimizer_fills_tank_when_no_cheaper_station_is_reachable():
    stations = [
        station("current", 400, "3.000"),
        station("next", 700, "4.000"),
        station("later", 1050, "3.500"),
    ]

    result = GreedyFuelOptimizer().optimize(stations, 1300)

    first_stop = result.fuel_stops[0]
    assert first_stop.opis_truckstop_id == "current"
    assert first_stop.gallons_bought == Decimal("40.000")
    assert first_stop.cost == Decimal("120.00")
    assert len(result.fuel_stops) >= 2


def test_route_with_stations_under_500_miles_apart_is_feasible():
    stations = [
        station("first", 450, "3.500"),
        station("second", 900, "3.400"),
        station("third", 1350, "3.300"),
    ]

    result = GreedyFuelOptimizer().optimize(stations, 1700)

    assert len(result.fuel_stops) >= 3
    assert all(
        later.mile_marker - earlier.mile_marker <= 500
        for earlier, later in zip(
            result.fuel_stops,
            result.fuel_stops[1:],
        )
    )


def test_long_route_requires_multiple_fuel_stops():
    stations = [
        station("first", 400, "3.500"),
        station("second", 800, "3.400"),
        station("third", 1200, "3.300"),
    ]

    result = GreedyFuelOptimizer().optimize(stations, 1500)

    assert len(result.fuel_stops) >= 2
    assert result.total_fuel_cost > 0


def test_optimizer_deduplicates_opis_ids_and_orders_stations():
    stations = [
        station("same", 450, "3.500"),
        station("later", 800, "3.200"),
        station("same", 400, "3.000"),
    ]

    result = GreedyFuelOptimizer().optimize(stations, 1000)

    stop_ids = [stop.opis_truckstop_id for stop in result.fuel_stops]
    assert stop_ids.count("same") <= 1
    assert [stop.mile_marker for stop in result.fuel_stops] == sorted(
        stop.mile_marker for stop in result.fuel_stops
    )


def test_optimizer_raises_structured_error_for_impossible_route():
    with pytest.raises(NoReachableFuelStopError) as exc_info:
        GreedyFuelOptimizer().optimize(
            [station("only", 400, "3.000")],
            1000,
        )

    assert exc_info.value.as_dict() == {
        "error": "NO_REACHABLE_FUEL_STOP",
        "message": (
            "No geocoded fuel station was found within 500 miles "
            "of the route segment."
        ),
    }
