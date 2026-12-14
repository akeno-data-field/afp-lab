"""Explicit ground, surface and terminal context for propagation calculations.

Configuration validation and snapshots use only the standard library. Dataset
resolution is an execution step; merely editing a Field never opens a raster.
"""
from collections import OrderedDict
import copy
import hashlib
import json
import math
import re

SCHEMA = 'afp-environment-v1'
PROPAGATION_SCHEMA = 'afp-propagation-v1'
TERRAIN_MODEL = 'fspl-dominant-knife-edge-v1'
SURFACE_MODEL = 'surface-dominant-knife-edge-v1'
P2108_MODEL = 'terrain-p2108-height-v1'
from .obstacle_loss import MODEL as OBSTACLE_MODEL
MODELS = (TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL, OBSTACLE_MODEL)
RADIO_BOUNDS = {
    'frequency_mhz': (100, 6000), 'tx_dbm': (-50, 40),
    'sensitivity_dbm': (-180, -40), 'extra_loss_db': (0, 100),
    'antenna_gain_db': (-30, 30),
}
CLUTTER_HEIGHTS = {
    'WATER_SEA': 10.0, 'OPEN_RURAL': 10.0, 'SUBURBAN': 10.0,
    'URBAN': 15.0, 'TREES_FOREST': 15.0, 'DENSE_URBAN': 20.0,
}
UNKNOWN_CODES = frozenset({
    'ground_nodata', 'surface_nodata', 'environment_inconsistent',
    'surface_outside_coverage', 'ground_outside_coverage', 'same_assumed_hard_obstacle',
    'endpoint_surface_ambiguous', 'geometry_resolution_failed',
    'clutter_context_missing',
})


class EnvironmentError(ValueError):
    """Machine-readable errors; only explicitly listed codes mean unknown RF."""

    def __init__(self, code, message, context=None):
        super().__init__(message)
        self.code = code
        self.context = copy.deepcopy(context or {})

    @property
    def is_unknown(self):
        return self.code in UNKNOWN_CODES


def canonical_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _object(value, allowed, name, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise EnvironmentError('invalid_environment', f'{name}: invalid fields')
    return value


def _positive(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise EnvironmentError('invalid_environment', f'{name}: expected a finite positive number')
    return float(value)


def normalize_clutter(value):
    """A missing context stays missing; no automatic rural classification."""
    if value is None:
        return None
    _object(value, {'type', 'reference_height_m', 'street_width_m', 'basis', 'note'},
            'clutter', {'type'})
    kind = value['type']
    if not isinstance(kind, str) or kind not in CLUTTER_HEIGHTS:
        raise EnvironmentError('invalid_environment', 'Unknown clutter type')
    basis = value.get('basis', 'standard_default')
    if basis not in ('standard_default', 'user_estimate'):
        raise EnvironmentError('invalid_environment', 'Unknown clutter evidence basis')
    note = value.get('note', '')
    if not isinstance(note, str) or len(note) > 2000:
        raise EnvironmentError('invalid_environment', 'clutter.note: expected text up to 2000 characters')
    return {
        'type': kind,
        'reference_height_m': _positive(value.get('reference_height_m', CLUTTER_HEIGHTS[kind]),
                                        'clutter.reference_height_m'),
        'street_width_m': _positive(value.get('street_width_m', 27.0), 'clutter.street_width_m'),
        'basis': basis, 'note': note,
    }


def normalize_environment(value=None):
    """Validate and copy an environment without files, network or optional deps."""
    if value is None:
        value = {'schema': SCHEMA, 'ground': {'kind': 'gsi_dem'}}
    _object(value, {'schema', 'ground', 'surface', 'sites', 'receiver_clutter', 'classification_layers'},
            'environment', {'schema', 'ground'})
    if value['schema'] != SCHEMA:
        raise EnvironmentError('invalid_environment', 'Unknown environment schema')
    ground = value['ground']
    _object(ground, {'kind', 'dataset_id', 'revision_sha256'}, 'environment.ground', {'kind'})
    if ground['kind'] == 'gsi_dem':
        if set(ground) != {'kind'}:
            raise EnvironmentError('invalid_environment', 'GSI ground does not accept a dataset reference')
        ground = {'kind': 'gsi_dem'}
    elif ground['kind'] == 'registered_dem':
        if set(ground) != {'kind', 'dataset_id', 'revision_sha256'}:
            raise EnvironmentError('invalid_environment', 'Registered DEM requires dataset ID and revision')
        if not isinstance(ground['dataset_id'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', ground['dataset_id']):
            raise EnvironmentError('invalid_environment', 'Invalid dataset ID')
        if not isinstance(ground['revision_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', ground['revision_sha256']):
            raise EnvironmentError('invalid_environment', 'Invalid dataset revision SHA-256')
        ground = dict(ground)
    else:
        raise EnvironmentError('invalid_environment', 'Unknown ground provider')
    surface = value.get('surface')
    if surface is not None:
        if surface != {'kind': 'dataset_surface'} or ground['kind'] != 'registered_dem':
            raise EnvironmentError('invalid_environment', 'Surface requires the selected registered dataset')
        surface = dict(surface)
    sites = value.get('sites', {})
    if not isinstance(sites, dict) or len(sites) > 256:
        raise EnvironmentError('invalid_environment', 'environment.sites: expected at most 256 node contexts')
    normalized_sites = {}
    for ident, site in sites.items():
        if not isinstance(ident, str) or not re.fullmatch(r'[1-9][0-9]*', ident):
            raise EnvironmentError('invalid_environment', 'Site keys must be positive physical node ID strings')
        _object(site, {'clutter'}, f'site {ident}')
        normalized_sites[ident] = {'clutter': normalize_clutter(site.get('clutter'))}
    result = {'schema': SCHEMA, 'ground': ground, 'surface': surface,
            'sites': normalized_sites,
            'receiver_clutter': normalize_clutter(value.get('receiver_clutter'))}
    if 'classification_layers' in value:
        from .classification_layers import normalize_refs
        try: refs = normalize_refs(value['classification_layers'])
        except ValueError as exc: raise EnvironmentError('invalid_environment', str(exc)) from exc
        if refs: result['classification_layers'] = refs
    return result


validate_environment = normalize_environment


def normalize_radio_settings(value):
    """The five existing radio-profile values, without importing terrain code."""
    if not isinstance(value, dict) or set(value) != set(RADIO_BOUNDS):
        raise EnvironmentError('invalid_propagation', 'All five propagation settings are required')
    result = {}
    for name, (lo, hi) in RADIO_BOUNDS.items():
        v = value[name]
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            raise EnvironmentError('invalid_propagation', f'{name}: expected number {lo}..{hi}')
        result[name] = float(v)
    return result


def normalize_propagation(value=None):
    """Pure structural validation; completeness is checked immediately before use."""
    if value is None:
        value = {'schema': PROPAGATION_SCHEMA, 'model_id': TERRAIN_MODEL}
    _object(value, {'schema', 'model_id', 'extra_loss_policy', 'surface_sampling', 'obstacle_profile', 'diffraction_engine'},
            'propagation', {'schema', 'model_id'})
    if value['schema'] != PROPAGATION_SCHEMA or value['model_id'] not in MODELS:
        raise EnvironmentError('invalid_propagation', 'Unknown propagation schema or model')
    sampling = value.get('surface_sampling', {})
    _object(sampling, {'algorithm', 'curve_tolerance_cells', 'max_transform_depth'}, 'surface_sampling')
    algorithm = sampling.get('algorithm', 'native-cell-entry-mid-exit-v1')
    tolerance = _positive(sampling.get('curve_tolerance_cells', .1), 'curve_tolerance_cells')
    depth = sampling.get('max_transform_depth', 24)
    if algorithm != 'native-cell-entry-mid-exit-v1' or tolerance > .1 or type(depth) is not int or not 1 <= depth <= 24:
        raise EnvironmentError('invalid_propagation', 'Unsupported surface sampling settings')
    policies = value.get('extra_loss_policy', {})
    if not isinstance(policies, dict) or len(policies) > 128:
        raise EnvironmentError('invalid_propagation', 'extra_loss_policy must be a profile-ID map')
    normalized = {}
    for ident, policy in policies.items():
        if not isinstance(ident, str) or not ident or len(ident) > 128:
            raise EnvironmentError('invalid_propagation', 'Invalid extra-loss profile ID')
        _object(policy, {'settings', 'action', 'basis', 'note'}, 'extra_loss_policy entry',
                {'settings', 'action'})
        action, basis, note = policy['action'], policy.get('basis', 'unspecified'), policy.get('note', '')
        if action not in ('retain', 'omit') or basis not in ('non_clutter', 'unspecified'):
            raise EnvironmentError('invalid_propagation', 'Unsupported extra-loss decision or basis')
        if not isinstance(note, str) or len(note) > 2000:
            raise EnvironmentError('invalid_propagation', 'extra-loss note must be text up to 2000 characters')
        normalized[ident] = {'settings': normalize_radio_settings(policy['settings']),
                             'action': action, 'basis': basis, 'note': note}
    result = {'schema': PROPAGATION_SCHEMA, 'model_id': value['model_id'],
            'extra_loss_policy': normalized,
            'surface_sampling': {'algorithm': algorithm, 'curve_tolerance_cells': tolerance,
                                 'max_transform_depth': depth}}
    if value['model_id'] == OBSTACLE_MODEL:
        from .obstacle_loss import normalize_profile
        try:
            result['obstacle_profile'] = normalize_profile(value.get('obstacle_profile'))
        except ValueError as exc:
            raise EnvironmentError('invalid_propagation', str(exc)) from exc
    elif 'obstacle_profile' in value:
        raise EnvironmentError('invalid_propagation', 'Obstacle profile requires the obstacle-aware model')
    from .diffraction_engines import ENGINES, SINGLE
    engine = value.get('diffraction_engine', SINGLE)
    if not isinstance(engine, str) or engine not in ENGINES:
        raise EnvironmentError('invalid_propagation', 'Unsupported diffraction engine')
    if engine != SINGLE:
        result['diffraction_engine'] = engine
    return result


validate_propagation = normalize_propagation


def environmental_error(exc, *, context=None):
    """Preserve known provider error codes and never turn generic failures into RF."""
    if isinstance(exc, EnvironmentError):
        return exc
    code = getattr(exc, 'code', None)
    if code:
        return EnvironmentError(code, str(exc), getattr(exc, 'context', context))
    if isinstance(exc, ValueError) and any(token in str(exc) for token in
            ('No GSI elevation data at ', 'Offline cache missing ')):
        return EnvironmentError('ground_nodata', str(exc), context)
    return None


class EnvironmentContext:
    """Resolved, run-local providers with a bounded, reusable geometry cache."""

    def __init__(self, config, ground_provider, raster=None, *, geometry_limit=4_000_000,
                 evaluation_limit=12_000_000, owns_raster=True):
        self.config = normalize_environment(config)
        self.ground_provider = ground_provider
        self.raster = raster
        self._owns_raster = owns_raster
        self.classification_store = None
        self._classifier = None
        self.classification_work = 0
        self.digest = canonical_digest(self.config)
        self._geometry_cache = OrderedDict()
        self._cached_sample_count = 0
        if type(geometry_limit) is not int or geometry_limit < 3 or type(evaluation_limit) is not int or evaluation_limit < 3:
            raise EnvironmentError('computation_limit', 'Run sample budgets must be integers >= 3')
        self.geometry_limit = geometry_limit
        self.evaluation_limit = evaluation_limit
        # Only a scoped, tracked coverage run can confirm cumulative work.
        self.interactive_budget = False
        self.metrics = {'geometry_samples': 0, 'profile_evaluations': 0,
                        'evaluated_links': 0, 'unknown_links': 0}

    def sample(self, lat, lon):
        try:
            value = self.ground_provider.sample(lat, lon)
        except (ValueError, OSError, RuntimeError) as exc:
            converted = environmental_error(exc, context={'lat': lat, 'lon': lon})
            if converted is not None:
                raise converted from exc
            raise
        if type(value) not in (int, float) or not math.isfinite(value):
            raise EnvironmentError('ground_nodata', 'Ground sample is not a finite elevation',
                                   {'lat': lat, 'lon': lon})
        return float(value)

    @property
    def provenance(self):
        return copy.deepcopy(getattr(self.ground_provider, 'provenance', {}))

    def classifier(self):
        refs = self.config.get('classification_layers', [])
        if not refs: return None
        if self._classifier is None:
            from .classification_layers import ClassificationContext
            if self.classification_store is None: raise EnvironmentError('classification_unavailable', 'Classification registry is not configured')
            try: self._classifier = ClassificationContext(self.classification_store, refs)
            except (ImportError, ValueError, OSError, RuntimeError) as exc:
                raise EnvironmentError('classification_unavailable', str(exc)) from exc
        return self._classifier

    def snapshot(self):
        provider = self.raster.snapshot() if self.raster is not None else self.provenance
        result = {'schema': 'afp-environment-snapshot-v1', 'config': copy.deepcopy(self.config),
                 'config_sha256': self.digest, 'provider': copy.deepcopy(provider)}
        if self._classifier is not None:
            result['classification'] = copy.deepcopy(self._classifier.snapshot())
        return result

    def clutter_for(self, endpoint):
        # Only virtual receivers (ID 0) use a range-wide assumption. An absent
        # physical site must never silently inherit that assumption.
        if endpoint.get('id') == 0 or endpoint.get('virtual_receiver') is True:
            return copy.deepcopy(self.config['receiver_clutter'])
        return copy.deepcopy(self.config['sites'].get(str(endpoint.get('id')), {}).get('clutter'))

    def cached_geometry(self, key):
        if key in self._geometry_cache:
            self._geometry_cache.move_to_end(key)
            return self._geometry_cache[key]
        return None

    def cache_geometry(self, key, geometry):
        size = len(geometry['samples'])
        if size > 200_000:
            return
        while self._geometry_cache and (len(self._geometry_cache) >= 8 or self._cached_sample_count + size > 200_000):
            _, old = self._geometry_cache.popitem(last=False)
            self._cached_sample_count -= len(old['samples'])
        self._geometry_cache[key] = geometry
        self._cached_sample_count += size

    @property
    def geometry_remaining(self):
        return self.geometry_limit - self.metrics['geometry_samples']

    @property
    def evaluation_remaining(self):
        return self.evaluation_limit - self.metrics['profile_evaluations']

    def account_work(self, sample_count, *, geometry=False, evaluation=False):
        """Charge work even when a path is unknown; the context is one run."""
        if type(sample_count) is not int or sample_count < 0:
            raise EnvironmentError('model_calculation_failed', 'Provider returned an invalid sample count')
        if geometry:
            self.metrics['geometry_samples'] += sample_count
        if evaluation:
            self.metrics['profile_evaluations'] += sample_count
        if not self.interactive_budget and (self.geometry_remaining < 0 or self.evaluation_remaining < 0):
            raise EnvironmentError('computation_limit', 'Environment run exceeded its sample budget',
                                   {**self.metrics, 'geometry_limit': self.geometry_limit,
                                    'evaluation_limit': self.evaluation_limit})

    def close(self):
        if self._classifier is not None:
            self._classifier.close()
            self._classifier = None
        if self._owns_raster and self.raster is not None and hasattr(self.raster, 'close'):
            self.raster.close()
        self._geometry_cache.clear()
        self._cached_sample_count = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def resolve_environment(config, default_dem, dataset_store=None, *, shared_raster=None):
    """Resolve execution resources; registered data never falls back to GSI."""
    if isinstance(config, EnvironmentContext):
        return config
    normalized = normalize_environment(config)
    if isinstance(default_dem, EnvironmentContext) and default_dem.config == normalized:
        return default_dem
    if shared_raster is not None and normalized['ground']['kind'] != 'registered_dem':
        raise EnvironmentError('invalid_environment', 'Only registered rasters may be shared')
    if normalized['ground']['kind'] == 'gsi_dem':
        if default_dem is None or not callable(getattr(default_dem, 'sample', None)):
            raise EnvironmentError('dataset_unavailable', 'A ground provider is required')
        ctx = EnvironmentContext(normalized, default_dem)
        ctx.classification_store = dataset_store
        return ctx
    if dataset_store is None:
        raise EnvironmentError('dataset_unavailable', 'Registered environment dataset store is not configured',
                               normalized['ground'])
    from .raster_surface import RasterEnvironment
    ground = normalized['ground']
    try:
        if shared_raster is None:
            raster = RasterEnvironment(dataset_store, ground['dataset_id'], ground['revision_sha256'])
        else:
            from pathlib import Path
            expected = Path(dataset_store).resolve() / ground['dataset_id'] / ground['revision_sha256']
            if not isinstance(shared_raster, RasterEnvironment) or shared_raster.directory != expected:
                raise EnvironmentError('invalid_environment', 'Shared raster belongs to a different revision')
            raster = shared_raster
    except (ValueError, OSError, RuntimeError) as exc:
        converted = environmental_error(exc)
        if converted is not None:
            raise converted from exc
        raise
    ctx = EnvironmentContext(normalized, raster, raster, owns_raster=shared_raster is None)
    ctx.classification_store = dataset_store
    return ctx
