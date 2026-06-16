from abc import ABC, abstractmethod
from decimal import Decimal, ROUND_HALF_UP

from apps.common.exceptions import NoReachableFuelStopError
from apps.fuel_planner.dtos import FuelOptimizationResult, FuelStop

GALLON_QUANTUM = Decimal("0.001")
CURRENCY_QUANTUM = Decimal("0.01")


class FuelOptimizer(ABC):
    @abstractmethod
    def optimize(self, stations, route_distance_miles):
        raise NotImplementedError


class GreedyFuelOptimizer(FuelOptimizer):
    """
    Greedy fuel optimizer for the assignment's fixed vehicle assumptions.

    Example:
        Route: 900 miles
        Start tank: full, so the truck can drive the first 500 miles for free.
        Stations:
            A at mile 450, price 3.50
            B at mile 700, price 3.10

        The truck cannot reach the destination from the start, so it first
        chooses station A because it is reachable. At A, station B is cheaper
        and reachable, so the truck buys only enough fuel to reach B. At B, it
        buys enough fuel to finish the route.
    """

    VEHICLE_RANGE_MILES = Decimal("500")
    MPG = Decimal("10")
    TANK_SIZE_GALLONS = Decimal("50")

    def optimize(self, stations, route_distance_miles):
        route_distance = self._decimal(route_distance_miles)
        if route_distance < 0:
            raise ValueError("Route distance cannot be negative")
        if route_distance <= self.VEHICLE_RANGE_MILES:
            return FuelOptimizationResult([], Decimal("0.00"))

        candidates = self._ordered_unique_candidates(stations, route_distance)
        current_position = Decimal("0")
        fuel_gallons = self.TANK_SIZE_GALLONS
        current_station = None
        stops = []

        # Keep choosing the next station until the remaining route fits in the
        # fuel already in the tank.
        while route_distance - current_position > fuel_gallons * self.MPG:
            if current_station is None:
                # We start full. Since no fuel has been bought yet, choose the
                # cheapest reachable first stop, preferring the farther one on
                # ties to preserve range.
                reachable = self._reachable_stations(
                    candidates,
                    current_position,
                    fuel_gallons * self.MPG,
                )
                if not reachable:
                    raise NoReachableFuelStopError()
                next_station = min(
                    reachable,
                    key=lambda station: (
                        self._decimal(station.retail_price),
                        -self._decimal(station.mile_marker),
                    ),
                )
            else:
                distance_to_destination = route_distance - current_position
                if distance_to_destination <= self.VEHICLE_RANGE_MILES:
                    # Destination is within a full tank from here. Buy only the
                    # extra gallons needed to finish.
                    gallons_to_finish = distance_to_destination / self.MPG
                    gallons_bought = max(
                        Decimal("0"),
                        gallons_to_finish - fuel_gallons,
                    )
                    if gallons_bought > 0:
                        stops.append(
                            self._fuel_stop(current_station, gallons_bought)
                        )
                        fuel_gallons += gallons_bought
                    fuel_gallons -= gallons_to_finish
                    current_position = route_distance
                    break

                reachable = self._reachable_stations(
                    candidates,
                    current_position,
                    self.VEHICLE_RANGE_MILES,
                )
                if not reachable:
                    raise NoReachableFuelStopError()

                current_price = self._decimal(current_station.retail_price)
                # If cheaper fuel is ahead and reachable, buy the minimum
                # needed to get there. Otherwise, fill the tank and drive to
                # the cheapest reachable station.
                cheaper_stations = [
                    station
                    for station in reachable
                    if self._decimal(station.retail_price) < current_price
                ]
                if cheaper_stations:
                    next_station = cheaper_stations[0]
                    gallons_bought = self._gallons_needed(
                        current_position,
                        next_station,
                        fuel_gallons,
                    )
                else:
                    next_station = min(
                        reachable,
                        key=lambda station: (
                            self._decimal(station.retail_price),
                            -self._decimal(station.mile_marker),
                        ),
                    )
                    gallons_bought = self.TANK_SIZE_GALLONS - fuel_gallons

                if gallons_bought > 0:
                    stops.append(
                        self._fuel_stop(current_station, gallons_bought)
                    )
                    fuel_gallons += gallons_bought

            distance_travelled = (
                self._decimal(next_station.mile_marker) - current_position
            )
            fuel_gallons -= distance_travelled / self.MPG
            current_position = self._decimal(next_station.mile_marker)
            current_station = next_station

        if current_station is not None:
            # The loop can end immediately after arriving at the last selected
            # station. If current fuel is not enough to finish, buy the exact
            # remaining amount here.
            gallons_to_finish = (
                (route_distance - current_position) / self.MPG
            )
            gallons_bought = max(
                Decimal("0"),
                gallons_to_finish - fuel_gallons,
            )
            if gallons_bought > 0:
                stops.append(self._fuel_stop(current_station, gallons_bought))

        total_cost = sum(
            (stop.cost for stop in stops),
            start=Decimal("0.00"),
        ).quantize(CURRENCY_QUANTUM)
        return FuelOptimizationResult(stops, total_cost)

    def _ordered_unique_candidates(self, stations, route_distance):
        # The database is already deduped by OPIS ID, but keeping this guard
        # makes the optimizer safe to use with hand-built test data too.
        unique = {}
        for station in sorted(
            stations,
            key=lambda item: (
                self._decimal(item.mile_marker),
                str(item.opis_truckstop_id),
            ),
        ):
            station_id = str(station.opis_truckstop_id)
            mile_marker = self._decimal(station.mile_marker)
            if (
                station_id not in unique
                and Decimal("0") < mile_marker < route_distance
            ):
                unique[station_id] = station
        return list(unique.values())

    def _reachable_stations(self, stations, current_position, range_miles):
        range_end = current_position + range_miles
        return [
            station
            for station in stations
            if current_position
            < self._decimal(station.mile_marker)
            <= range_end
        ]

    def _gallons_needed(self, current_position, station, fuel_gallons):
        required = (
            self._decimal(station.mile_marker) - current_position
        ) / self.MPG
        return max(Decimal("0"), required - fuel_gallons)

    def _fuel_stop(self, station, gallons_bought):
        gallons = gallons_bought.quantize(
            GALLON_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
        price = self._decimal(station.retail_price)
        cost = (gallons * price).quantize(
            CURRENCY_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
        return FuelStop(
            opis_truckstop_id=str(station.opis_truckstop_id),
            mile_marker=float(station.mile_marker),
            retail_price=price,
            latitude=float(station.latitude),
            longitude=float(station.longitude),
            gallons_bought=gallons,
            cost=cost,
        )

    @staticmethod
    def _decimal(value):
        return value if isinstance(value, Decimal) else Decimal(str(value))
