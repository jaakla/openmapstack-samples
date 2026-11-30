"""Thin declarative city profiles and adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from core.schema import CityInputs

from .riga.adapter import load_city as load_riga
from .tartu.adapter import load_city as load_tartu

CITY_LOADERS: dict[str, Callable[[Path], CityInputs]] = {
    "tartu": load_tartu,
    "riga": load_riga,
}
