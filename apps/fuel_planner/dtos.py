from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class FuelStop:
    opis_truckstop_id: str
    mile_marker: float
    retail_price: Decimal
    latitude: float
    longitude: float
    gallons_bought: Decimal
    cost: Decimal


@dataclass(frozen=True)
class FuelOptimizationResult:
    fuel_stops: list[FuelStop]
    total_fuel_cost: Decimal


@dataclass(frozen=True)
class FuelPlanResult:
    route_distance_miles: float
    total_gallons_needed: Decimal
    total_fuel_cost: Decimal
    fuel_stops: list[dict]
    route_geojson: dict
    fuel_stop_markers: list[dict]

    def as_dict(self):
        return {
            "route_distance_miles": round(self.route_distance_miles, 2),
            "total_gallons_needed": float(self.total_gallons_needed),
            "total_fuel_cost": float(self.total_fuel_cost),
            "fuel_stops": self.fuel_stops,
            "map": {
                "route_geojson": self.route_geojson,
                "fuel_stop_markers": self.fuel_stop_markers,
            },
        }
