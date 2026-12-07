"""Explicit radio hypotheses for terrain prediction, independent of AFP packets."""
import re
from .terrain import number

TECHNOLOGIES = ('lora', 'esp_now', 'esp_now_lr')
STATUS = ('hypothesis', 'vendor_reference', 'measured')
BOUNDS = {
    'frequency_mhz': (100, 6000),
    'tx_dbm': (-50, 40),
    'sensitivity_dbm': (-180, -40),
    'extra_loss_db': (0, 100),
    'antenna_gain_db': (-30, 30),
}


def validate_profile(profile):
    """Return a normalized, JSON-compatible snapshot; do not imply certification."""
    if not isinstance(profile, dict) or set(profile) != {'id', 'technology', 'status', 'source', 'settings'}:
        raise ValueError('Radio profile requires id, technology, status, source and settings')
    ident = profile['id']
    if not isinstance(ident, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', ident):
        raise ValueError('Invalid radio profile id')
    if profile['technology'] not in TECHNOLOGIES or profile['status'] not in STATUS:
        raise ValueError('Unknown radio technology or evidence status')
    source = profile['source']
    if not isinstance(source, str) or not source.strip() or len(source) > 2000:
        raise ValueError('Radio profile requires an evidence source or assumption description')
    settings = profile['settings']
    if not isinstance(settings, dict) or set(settings) != set(BOUNDS):
        raise ValueError('Radio profile requires all five propagation settings explicitly')
    settings = {k: number(settings[k], k, *bounds) for k, bounds in BOUNDS.items()}
    if profile['technology'] in ('esp_now', 'esp_now_lr') and not 2412 <= settings['frequency_mhz'] <= 2484:
        raise ValueError('ESP-NOW comparison requires a 2.4 GHz channel frequency')
    return dict(id=ident, technology=profile['technology'], status=profile['status'],
                source=source, settings=settings)
