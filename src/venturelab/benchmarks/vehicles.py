"""Reconstruct four U.S. gasoline-vehicle label ratings from published whole MPG."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from venturelab.finance._units import FINANCE_CONTEXT

from .comparison import compare


@dataclass(frozen=True)
class Vehicle:
    product: str
    vehicle_id: int
    engine: str
    transmission: str
    drive: str
    fuel: str
    city: int
    highway: int
    combined: int
    trim_source: tuple[str, str, str] | None = None


_VEHICLES = {
    "toyota-prius-le-2024": Vehicle(
        "Toyota Prius LE FWD",
        47243,
        "2.0 L four-cylinder non-plug-in hybrid",
        "Automatic (variable gear ratios)",
        "Front-wheel drive",
        "Regular gasoline",
        57,
        56,
        57,
        (
            "Toyota",
            "https://www.toyota.com/content/dam/toyota/brochures/pdf/2024/prius_ebrochure.pdf",
            "2024 Prius specifications, disclosure 1 for LE FWD.",
        ),
    ),
    "honda-civic-lx-2024": Vehicle(
        "Honda Civic LX Sedan",
        47071,
        "2.0 L four-cylinder",
        "Automatic (variable gear ratios)",
        "Front-wheel drive",
        "Regular gasoline",
        31,
        40,
        35,
        (
            "Honda",
            "https://www.hondainfocenter.com/2024/Civic-Sedan/Feature-Guide/EPA-Fuel-Economy-Ratings/",
            "2024 Civic Sedan, EPA mileage ratings, LX CVT column.",
        ),
    ),
    "ford-f150-raptor-r-2024": Vehicle(
        "Ford F-150 Raptor R 4WD",
        47617,
        "5.2 L supercharged eight-cylinder",
        "Automatic (S10)",
        "Part-time four-wheel drive",
        "Regular gasoline",
        10,
        15,
        12,
    ),
    "mazda-mx5-miata-sport-2024": Vehicle(
        "Mazda MX-5 Miata Sport",
        47756,
        "2.0 L four-cylinder",
        "Six-speed manual",
        "Rear-wheel drive",
        "Premium gasoline",
        26,
        34,
        29,
        (
            "Mazda",
            "https://news.mazdausa.com/2024-01-25-24MY-2024-Mazda-MX-5-Miata-Pricing-and-Packaging",
            "2024 model announcement, MX-5 Miata Sport and its standard six-speed manual. "
            "The EPA record covers the manual MX-5 configuration shared by multiple trims.",
        ),
    ),
}
CASE_IDS = tuple(_VEHICLES)


def _combined(city: Decimal, highway: Decimal) -> Decimal:
    return 1 / (Decimal("0.55") / city + Decimal("0.45") / highway)


def run(case_id: str) -> dict:
    """Compare the rounded-label reconstruction against the reported combined rating."""
    vehicle = _VEHICLES[case_id]
    record_id = f"feg-vehicle-{vehicle.vehicle_id}"
    sources = [
        {
            "id": record_id,
            "title": f"FuelEconomy.gov model year 2024 vehicle record {vehicle.vehicle_id}",
            "publisher": "U.S. Department of Energy and Environmental Protection Agency",
            "url": f"https://www.fueleconomy.gov/ws/rest/vehicle/{vehicle.vehicle_id}",
            "locator": (
                f"Record {vehicle.vehicle_id}. Primary-fuel label fields city08, highway08 and comb08. "
                "Configuration fields year, model, displ, cylinders, trany, drive and fuelType1."
            ),
            "description": "Adjusted U.S. gasoline MPG estimates for this engine, drivetrain and transmission.",
        },
        {
            "id": "epa-combined-rule-2024",
            "title": "Calculation of fuel economy and CO₂ emission values for labeling",
            "publisher": "U.S. Environmental Protection Agency",
            "url": "https://www.govinfo.gov/content/pkg/CFR-2024-title40-vol32/pdf/CFR-2024-title40-vol32-part600.pdf",
            "locator": "40 CFR § 600.210–12(c)(1)(i), 2024 edition.",
            "description": "The gasoline label uses unrounded city and highway MPG, a 55/45 harmonic average, and whole-MPG output.",
        },
    ]
    if vehicle.trim_source:
        maker, url, locator = vehicle.trim_source
        sources.append(
            {
                "id": f"trim-{vehicle.vehicle_id}",
                "title": f"{maker} 2024 U.S. trim specifications",
                "publisher": maker,
                "url": url,
                "locator": locator,
                "description": "Manufacturer identification of the selected retail trim.",
            }
        )
    with localcontext(FINANCE_CONTEXT):
        city, highway = Decimal(vehicle.city), Decimal(vehicle.highway)
        half = Decimal("0.5")
        estimate = _combined(city, highway)
        # The harmonic mean increases with either positive MPG input. Opposite
        # corners of the input rounding rectangle give its lower and upper limits.
        bounds = (_combined(city - half, highway - half), _combined(city + half, highway + half))
    label = "Combined gasoline fuel economy"
    return {
        "id": case_id,
        "product": vehicle.product,
        "period": "U.S. model year 2024",
        "inputs": {
            "vehicle_id": vehicle.vehicle_id,
            "engine": vehicle.engine,
            "transmission": vehicle.transmission,
            "drive": vehicle.drive,
            "primary_fuel": vehicle.fuel,
            "city_mpg": vehicle.city,
            "highway_mpg": vehicle.highway,
            "city_mile_share": "0.55",
            "highway_mile_share": "0.45",
            "input_display_step_mpg": 1,
        },
        "sources": sources,
        "methods": {
            label: "On one combined mile, gallons consumed are 0.55/city MPG + 0.45/highway MPG. "
            "Taking the reciprocal gives combined MPG. Vary each displayed input by half an MPG "
            "and compare the resulting range to the published combined label's rounding interval."
        },
        "comparisons": [
            compare(
                label,
                estimate,
                vehicle.combined,
                "mi/US gal",
                quantum="1",
                input_bounds=bounds,
                source_ids=(record_id, "epa-combined-rule-2024"),
            )
        ],
        "limitations": [
            "The comparator is a regulated test-derived label. Individual on-road mileage depends on the vehicle, route and driver.",
            "City and highway labels display whole MPG. The reconstructed interval represents display rounding only.",
        ],
        "unknowns": [
            {
                "label": "Owner annual fuel cost",
                "reason": "Owner annual miles, achieved MPG and local fuel price are unavailable.",
            }
        ],
    }
