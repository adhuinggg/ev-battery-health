"""
evbattery - track how much an electric vehicle's battery has worn out.

This file makes the `evbattery` folder a Python *package*. It also picks the
most useful tools from the modules inside, so other code can simply write:

    from evbattery import load_readings, analyze
"""

from .analysis import HealthReport, analyze, state_of_health
from .data import BatteryDataError, Reading, load_readings

__version__ = "1.0.0"

# __all__ lists the names that make up the package's public "menu".
__all__ = [
    "BatteryDataError",
    "HealthReport",
    "Reading",
    "analyze",
    "load_readings",
    "state_of_health",
    "__version__",
]
