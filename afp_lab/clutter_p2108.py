"""Lazy adapter to NTIA/ITS P.2108 section 3.1, without a replacement formula.

Reference implementation: https://github.com/NTIA/p2108 (v1.1), wrapped by
https://github.com/NTIA/p2108-python (proplib-p2108==1.1.0). This adapter validates
the finite domain before calling native code, including its early-zero branch.
"""
from functools import lru_cache
import hashlib
import importlib
import math
from pathlib import Path

from .environment import EnvironmentError, normalize_clutter

PACKAGE = 'proplib-p2108'
PACKAGE_VERSION = '1.1.0'
NATIVE_VERSION = '1.1'
ENUM_NAMES = {
    'WATER_SEA': 'WaterSea', 'OPEN_RURAL': 'OpenRural', 'SUBURBAN': 'Suburban',
    'URBAN': 'Urban', 'TREES_FOREST': 'TreesForest', 'DENSE_URBAN': 'DenseUrban',
}


def validate_frequency(frequency_mhz):
    if type(frequency_mhz) not in (int, float) or not math.isfinite(frequency_mhz) or not 30 <= frequency_mhz <= 3000:
        raise EnvironmentError('model_out_of_range', 'P.2108 section 3.1 requires 30..3000 MHz',
                               {'frequency_mhz': frequency_mhz})
    return float(frequency_mhz)


def validate_inputs(frequency_mhz, antenna_m, clutter):
    f = validate_frequency(frequency_mhz)
    if type(antenna_m) not in (int, float) or not math.isfinite(antenna_m) or antenna_m <= 0:
        raise EnvironmentError('model_out_of_range', 'P.2108 requires a finite positive actual antenna height')
    c = normalize_clutter(clutter)
    if c is None:
        raise EnvironmentError('clutter_context_missing', 'P.2108 terminal clutter context is required')
    return f, float(antenna_m), c


def requirements():
    """A static capability declaration, safe when the dependency is absent."""
    return {'provider': 'NTIA/ITS', 'package': PACKAGE, 'package_version': PACKAGE_VERSION,
            'native_version': NATIVE_VERSION, 'recommendation': 'ITU-R P.2108-2 (11/2026)',
            'section': '3.1', 'function': 'HeightGainTerminalCorrectionModel'}


@lru_cache(maxsize=1)
def _load_backend():
    try:
        api = importlib.import_module('ITS.ITU.PSeries.P2108')
        native_module = importlib.import_module('ITS.ITU.PSeries.P2108.p2108')
    except (ImportError, OSError, RuntimeError) as exc:
        raise EnvironmentError('dependency_unavailable',
                               'P.2108 requires proplib-p2108==1.1.0 and its supported native library',
                               {'package': PACKAGE, 'detail': str(exc)}) from exc
    if getattr(api, '__version__', None) != PACKAGE_VERSION:
        raise EnvironmentError('dependency_version_mismatch', 'Unsupported NTIA P.2108 package version',
                               {'expected': PACKAGE_VERSION, 'actual': getattr(api, '__version__', None)})
    try:
        native = Path(native_module.lib._name)
        digest = hashlib.sha256(native.read_bytes()).hexdigest()
    except (AttributeError, OSError, TypeError) as exc:
        raise EnvironmentError('dependency_unavailable', 'Cannot identify the P.2108 native library') from exc
    provenance = {**requirements(), 'native_library': native.name, 'native_sha256': digest}
    return api, provenance


def ensure_available():
    """Execution gate, never called by configuration normalization."""
    return dict(_load_backend()[1])


def height_gain(frequency_mhz, antenna_m, clutter):
    """Return additional terminal loss in dB using the native reference library."""
    frequency_mhz, antenna_m, clutter = validate_inputs(frequency_mhz, antenna_m, clutter)
    api, _ = _load_backend()
    try:
        enum = getattr(api.ClutterType, ENUM_NAMES[clutter['type']])
        value = api.HeightGainTerminalCorrectionModel(
            frequency_mhz / 1000.0, antenna_m, clutter['street_width_m'],
            clutter['reference_height_m'], enum)
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
        raise EnvironmentError('model_calculation_failed', 'NTIA P.2108 terminal correction failed',
                               {'detail': str(exc)}) from exc
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise EnvironmentError('model_calculation_failed', 'NTIA P.2108 returned an invalid loss')
    return float(value)


height_gain_terminal_correction = height_gain
