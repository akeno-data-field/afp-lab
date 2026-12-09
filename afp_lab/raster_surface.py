"""Optional, immutable GeoTIFF elevation datasets and explicit-distance DSM paths.

Importing this module and reading catalogue metadata needs only the standard
library. Rasterio is loaded when raster values are first requested.
"""
from collections import OrderedDict
from copy import deepcopy
import hashlib
import importlib.metadata
import importlib.util
import json
import math
from pathlib import Path
import re

from .terrain import latlon
from .surface_quality import SCHEMA_V2, FEATURES, SAMPLING_V2, policy as quality_policy, classify

SCHEMA = 'afp-environment-dataset-v1'
SAMPLING = 'native-cell-entry-mid-exit-v1'
ID_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')
HASH_PATTERN = re.compile(r'[0-9a-f]{64}\Z')
PIXEL_EPS = 1e-8
# Bound the exact-coordinate cache separately from the raster block cache.
PROJECTION_CACHE_POINTS = 32768
PROJECTION_CACHE_ENTRIES = 1024
COMPARISON_SAMPLE_POINTS = 200_000
COMPARISON_SAMPLE_ENTRIES = 1024


class RasterError(ValueError):
    """A stable reason code, suitable for a prediction's unknown/error state."""
    def __init__(self, code, message, context=None):
        super().__init__(message)
        self.code = code
        self.context = context or {}


def _rasterio():
    try:
        import rasterio
        import rasterio.warp
        import rasterio.windows
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        raise RasterError('dependency_unavailable',
                          'Rasterio is required for registered elevation data; install requirements-environment.txt') from exc
    return rasterio


def capabilities(*, probe=False):
    """Metadata is cheap by default; an execution-capabilities endpoint may probe."""
    try:
        available = importlib.util.find_spec('rasterio') is not None
    except (ImportError, ValueError):
        available = False
    try:
        version = importlib.metadata.version('rasterio') if available else None
    except importlib.metadata.PackageNotFoundError:
        version = None
    result = {'rasterio_available': available, 'rasterio_installed': available,
              'rasterio_version': version, 'rasterio_load_checked': False,
              'dataset_schema': SCHEMA, 'surface_sampling': SAMPLING,
              'dataset_schemas': [SCHEMA, SCHEMA_V2], 'surface_sampling_algorithms': [SAMPLING, SAMPLING_V2]}
    if probe:
        result['rasterio_load_checked'] = True
        try:
            rio = _rasterio()
        except RasterError as exc:
            result.update(rasterio_available=False, rasterio_error=exc.code)
        else:
            result.update(rasterio_available=True, rasterio_version=rio.__version__,
                          gdal_version=rio.__gdal_version__)
    return result


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def revision_digest(manifest):
    excluded = {'revision_sha256', 'label', 'state'}
    if manifest.get('schema') == SCHEMA_V2:
        excluded.add('retrieved_at')
    value = {key: item for key, item in manifest.items() if key not in excluded}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _identifier(value):
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise RasterError('dataset_unavailable', 'Invalid dataset ID')
    return value


def _revision(value):
    if not isinstance(value, str) or not HASH_PATTERN.fullmatch(value):
        raise RasterError('dataset_unavailable', 'Invalid dataset revision')
    return value


def _registered_path(directory, entry):
    name = entry.get('path')
    if not isinstance(name, str) or Path(name).name != name or name in ('.', '..'):
        raise RasterError('dataset_unavailable', 'Invalid registered raster path')
    path = directory / name
    if path.resolve().parent != directory.resolve():
        raise RasterError('dataset_unavailable', 'Registered raster escapes its revision directory')
    return path


def load_manifest(store, dataset_id, revision_sha256, *, verify_files=False):
    """Read frozen metadata without importing Rasterio or exposing paths to clients."""
    dataset_id = _identifier(dataset_id)
    revision_sha256 = _revision(revision_sha256)
    root = Path(store).resolve()
    directory = root / dataset_id / revision_sha256
    if not directory.resolve().is_relative_to(root):
        raise RasterError('dataset_unavailable', 'Dataset directory escapes its store')
    try:
        value = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
        if (value.get('schema') not in (SCHEMA, SCHEMA_V2) or value.get('dataset_id') != dataset_id
                or value.get('revision_sha256') != revision_sha256 or value.get('state') != 'ready'):
            raise RasterError('dataset_unavailable', 'Invalid registered dataset metadata')
        if revision_digest(value) != revision_sha256:
            raise RasterError('dataset_hash_mismatch', 'Registered manifest digest does not match its revision')
        if value['schema'] == SCHEMA_V2:
            if set(value.get('required_features', [])) != set(FEATURES) or value.get('sampling_requirement') != SAMPLING_V2:
                raise RasterError('dataset_unavailable', 'Unsupported required dataset features')
            if quality_policy(value.get('quality_policy')) != value.get('quality_policy'):
                raise RasterError('dataset_unavailable', 'Invalid fixed quality policy')
            if not isinstance(value.get('quality_report'), dict) or not isinstance(value.get('quality_assets'), list):
                raise RasterError('dataset_unavailable', 'Missing quality evidence')
        ground = value.get('ground_files')
        surface = value.get('surface_files', [])
        if not isinstance(ground, list) or not ground or not isinstance(surface, list):
            raise RasterError('dataset_unavailable', 'Dataset needs ground rasters')
        for entry in ground + surface + (value.get('quality_assets', []) if value['schema'] == SCHEMA_V2 else []):
            path = _registered_path(directory, entry)
            if not path.is_file():
                raise RasterError('dataset_unavailable', 'A registered raster is missing')
            if verify_files and file_sha256(path) != entry.get('sha256'):
                raise RasterError('dataset_hash_mismatch', 'A registered raster has changed')
    except RasterError:
        raise
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RasterError('dataset_unavailable', f'Cannot read registered dataset: {exc}') from exc
    return value


def public_snapshot(manifest):
    """The public catalogue deliberately contains no local or original file paths."""
    result = {key: deepcopy(manifest.get(key)) for key in (
        'schema', 'dataset_id', 'revision_sha256', 'label', 'state',
        'vertical_reference', 'vertical_unit', 'alignment_status',
        'alignment_evidence', 'source', 'license', 'acquisition_period',
        'retrieved_at', 'overlap_policy', 'bounds_wgs84', 'processing')}
    if manifest['schema'] == SCHEMA_V2:
        for key in ('required_features', 'sampling_requirement', 'quality_policy', 'quality_report', 'source_assets'):
            result[key] = deepcopy(manifest.get(key))
    for kind in ('ground_files', 'surface_files'):
        result[kind] = [{key: deepcopy(entry[key]) for key in (
            'sha256', 'crs', 'width', 'height', 'transform', 'bounds',
            'bounds_wgs84', 'pixel_size', 'area_or_point', 'quality', 'source_data') if key in entry}
            for entry in manifest.get(kind, [])]
    return result


def list_datasets(store):
    root = Path(store)
    if not root.is_dir():
        return []
    result = []
    for dataset in sorted(root.iterdir()):
        if not dataset.is_dir() or not ID_PATTERN.fullmatch(dataset.name):
            continue
        for revision in sorted(dataset.iterdir()):
            if not revision.is_dir() or not HASH_PATTERN.fullmatch(revision.name):
                continue
            try:
                result.append(public_snapshot(load_manifest(root, dataset.name, revision.name)))
            except RasterError as exc:
                result.append({'dataset_id': dataset.name, 'revision_sha256': revision.name,
                               'label': dataset.name, 'state': 'unavailable', 'reason': exc.code})
    return result


def _union(intervals):
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def _subtract(start, end, covered):
    if start == end:
        return [] if any(a <= start <= b for a, b in covered) else [(start, end)]
    pieces = [(start, end)]
    for left, right in covered:
        next_pieces = []
        for a, b in pieces:
            if right <= a or left >= b:
                next_pieces.append((a, b))
            else:
                if a < left:
                    next_pieces.append((a, left))
                if right < b:
                    next_pieces.append((right, b))
        pieces = next_pieces
    return pieces


def _touching_cells(value):
    integer = round(value)
    if abs(value - integer) <= PIXEL_EPS:
        return (integer - 1, integer)
    return (math.floor(value),)


def _sided_cell(value, towards):
    """Use a source cell's interior side at an exact ground-grid boundary."""
    integer = round(value)
    if abs(value - integer) <= PIXEL_EPS:
        if towards < integer - PIXEL_EPS:
            return integer - 1
        return integer
    return math.floor(value)


def _projected_bounds(points):
    """Enclose the actual transformed batch, not an approximate WGS84 box."""
    if not points:
        return None
    xmin = ymin = math.inf
    xmax = ymax = -math.inf
    for x, y in points:
        if not math.isfinite(x) or not math.isfinite(y):
            return None
        if x < xmin: xmin = x
        if x > xmax: xmax = x
        if y < ymin: ymin = y
        if y > ymax: ymax = y
    return xmin, ymin, xmax, ymax


def _outside_pixel_bounds(inverse, bounds, width, height):
    """Conservative affine enclosure, also valid for rotated/sheared rasters.

    Use the same arithmetic order as point lookup. The extrema of each
    signed affine term occur at an endpoint of the native CRS rectangle.
    Never prune on nonfinite bounds or within the native boundary tolerance.
    """
    if bounds is None:
        return False
    x0, y0, x1, y1 = bounds

    def limits(a, b, c):
        left, right = (x0, x1) if a >= 0 else (x1, x0)
        low, high = (y0, y1) if b >= 0 else (y1, y0)
        return a * left + b * low + c, a * right + b * high + c

    xmin, xmax = limits(inverse.a, inverse.b, inverse.c)
    ymin, ymax = limits(inverse.d, inverse.e, inverse.f)
    return (all(math.isfinite(v) for v in (xmin, xmax, ymin, ymax))
            and (xmax < -PIXEL_EPS or xmin > width + PIXEL_EPS
                 or ymax < -PIXEL_EPS or ymin > height + PIXEL_EPS))


def _pixel_points(inverse, projected):
    points = [(inverse.a * x + inverse.b * y + inverse.c,
               inverse.d * x + inverse.e * y + inverse.f) for x, y in projected]
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
        raise RasterError('geometry_resolution_failed', 'CRS transformation returned a nonfinite coordinate')
    return points


def _clip(x0, y0, x1, y1, width, height):
    lo, hi = 0.0, 1.0
    for origin, delta, upper in ((x0, x1 - x0, width), (y0, y1 - y0, height)):
        if delta == 0:
            if origin < -PIXEL_EPS or origin > upper + PIXEL_EPS:
                return None
        else:
            a, b = sorted(((-origin) / delta, (upper - origin) / delta))
            lo, hi = max(lo, a), min(hi, b)
            if lo > hi:
                return None
    return lo, hi


def _segment_cells(p0, p1, width, height, remaining):
    """Supercover in pixel space, including edge and corner-only contacts."""
    x0, y0 = p0
    x1, y1 = p1
    clipped = _clip(x0, y0, x1, y1, width, height)
    if clipped is None:
        return []
    lo, hi = clipped
    dx, dy = x1 - x0, y1 - y0
    events = {lo, hi}
    for origin, delta in ((x0, dx), (y0, dy)):
        if delta == 0:
            continue
        a, b = sorted((origin + delta * lo, origin + delta * hi))
        first, last = math.ceil(a), math.floor(b)
        if last - first + 1 > remaining:
            raise RasterError('computation_limit', 'DSM path exceeds the candidate sample budget',
                              {'sample_count': 3 * (last - first + 1)})
        events.update(t for edge in range(first, last + 1)
                      if lo <= (t := (edge - origin) / delta) <= hi)
    events = sorted(events)
    intervals = []
    for a, b in zip(events, events[1:]):
        t = (a + b) / 2
        columns = _touching_cells(x0 + dx * t)
        rows = _touching_cells(y0 + dy * t)
        for col in columns:
            for row in rows:
                if 0 <= row < height and 0 <= col < width:
                    intervals.append((a, b, row, col, len(rows) > 1 or len(columns) > 1))
    # A corner-only neighbour is not represented by any positive-length interval.
    for t in events:
        columns, rows = _touching_cells(x0 + dx * t), _touching_cells(y0 + dy * t)
        for col in columns:
            for row in rows:
                if 0 <= row < height and 0 <= col < width:
                    intervals.append((t, t, row, col, len(rows) > 1 and len(columns) > 1))
    if len(intervals) > remaining * 3:
        raise RasterError('computation_limit', 'DSM path exceeds the candidate sample budget',
                          {'sample_count': len(intervals)})
    return intervals


class RasterEnvironment:
    """A registered DEM provider; its optional DSM retains its own native grid."""
    def __init__(self, store, dataset_id, revision_sha256, *, cache_bytes=256 * 1024 * 1024):
        self.manifest = load_manifest(store, dataset_id, revision_sha256, verify_files=True)
        self.directory = Path(store).resolve() / dataset_id / revision_sha256
        self.provenance = public_snapshot(self.manifest)
        self.quality_policy = quality_policy(self.manifest.get('quality_policy'))
        self.sampling_algorithm = self.manifest.get('sampling_requirement', SAMPLING)
        if type(cache_bytes) is not int or cache_bytes < 0:
            raise ValueError('cache_bytes must be a nonnegative integer')
        self.cache_bytes = cache_bytes
        self._cache = OrderedDict()
        self._cache_size = 0
        self._readers = OrderedDict()
        # Keep immutable grid metadata even if a raster reader is evicted.
        # Unlike a geographic bounding-box shortcut, this does not assume a
        # north-up grid or linear transformation between coordinate systems.
        self._grids = {}
        self._projections = OrderedDict()
        self._projection_points = 0
        self._comparison_samples = None
        self._comparison_sample_points = 0
        self.comparison_sample_hits = 0
        self._rio = None
        self.block_reads = 0
        self.reader_opens = 0
        self.coordinate_transforms = 0
        self.sample_batches_rejected = 0
        self.sample_points_rejected = 0

    def snapshot(self):
        return deepcopy(self.provenance)

    def close(self):
        for reader in self._readers.values():
            reader.close()
        self._readers.clear()
        self._grids.clear()
        self._projections.clear()
        self._projection_points = 0
        self._cache.clear()
        self._cache_size = 0
        self._comparison_samples = None
        self._comparison_sample_points = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _reader(self, kind, index):
        key = (kind, index)
        if key in self._readers:
            self._readers.move_to_end(key)
            return self._readers[key]
        if self._rio is None:
            self._rio = _rasterio()
        entry = self.manifest[f'{kind}_files'][index]
        try:
            reader = self._rio.open(_registered_path(self.directory, entry))
        except Exception as exc:
            raise RasterError('dataset_unavailable', 'Cannot open a registered GeoTIFF') from exc
        self.reader_opens += 1
        if len(self._readers) >= 32:
            _, old = self._readers.popitem(last=False)
            old.close()
        self._readers[key] = reader
        return reader

    def _grid(self, kind, index):
        key = (kind, index)
        if key not in self._grids:
            # Use the actual registered file's metadata, just as before.
            # The file is hash-verified at context initialization; neither
            # its coordinate system nor affine is changed by reader eviction.
            reader = self._reader(kind, index)
            crs, transform = reader.crs, reader.transform
            self._grids[key] = (crs.to_wkt(), crs, transform, ~transform)
        return self._grids[key]

    def _project(self, crs_key, crs, positions):
        # Cache only exact ordered coordinate batches in the same CRS. Never
        # round coordinates, approximate a projection, or cache errors.
        size = len(positions)
        key = None
        if 0 < size <= PROJECTION_CACHE_POINTS:
            key = (crs_key, tuple(positions))
            if key in self._projections:
                self._projections.move_to_end(key)
                return self._projections[key]
        xs, ys = self._rio.warp.transform('EPSG:4326', crs,
                                        [lon for lat, lon in positions],
                                        [lat for lat, lon in positions])
        self.coordinate_transforms += 1
        result = tuple(zip(xs, ys))
        if key is not None and all(math.isfinite(x) and math.isfinite(y) for x, y in result):
            while self._projections and (
                    len(self._projections) >= PROJECTION_CACHE_ENTRIES
                    or self._projection_points + size > PROJECTION_CACHE_POINTS):
                _, previous = self._projections.popitem(last=False)
                self._projection_points -= len(previous)
            self._projections[key] = result
            self._projection_points += size
        return result

    def _pixels(self, kind, index, positions):
        crs_key, crs, _, inverse = self._grid(kind, index)
        try:
            projected = self._project(crs_key, crs, positions)
        except Exception as exc:
            raise RasterError('geometry_resolution_failed', 'Cannot transform the evaluation path to the raster CRS') from exc
        return _pixel_points(inverse, projected)

    def _candidate_pixels(self, kind, index, positions, batch):
        """Prune a point batch using its exact native-CRS enclosure.

        The caller resets the one-CRS scratch cache whenever the pending
        positions change. Reference points for sided lookup participate in
        the envelope as well, so nonfinite transformations cannot be hidden.
        Path subdivision and cell traversal are deliberately unchanged.
        """
        crs_key, crs, _, inverse = self._grid(kind, index)
        entry = self.manifest[f'{kind}_files'][index]
        if batch.get('crs') != crs_key:
            try:
                projected = self._project(crs_key, crs, positions)
                bounds = _projected_bounds(projected)
            except Exception as exc:
                raise RasterError('geometry_resolution_failed', 'Cannot transform the evaluation path to the raster CRS') from exc
            batch.clear()
            batch.update(crs=crs_key, projected=projected, bounds=bounds)
        if _outside_pixel_bounds(inverse, batch['bounds'], entry['width'], entry['height']):
            return None
        return _pixel_points(inverse, batch['projected'])

    def _cell(self, kind, index, row, col):
        reader = self._reader(kind, index)
        block_height, block_width = reader.block_shapes[0]
        br, bc = row // block_height, col // block_width
        key = (kind, index, br, bc)
        block = self._cache.get(key)
        if block is None:
            window = self._rio.windows.Window(bc * block_width, br * block_height,
                                              min(block_width, reader.width - bc * block_width),
                                              min(block_height, reader.height - br * block_height))
            try:
                block = reader.read(1, window=window, masked=True)
            except Exception as exc:
                raise RasterError('dataset_unavailable', 'Cannot read a registered elevation block') from exc
            self.block_reads += 1
            size = block.data.nbytes + getattr(block.mask, 'nbytes', 0)
            if size <= self.cache_bytes:
                while self._cache and self._cache_size + size > self.cache_bytes:
                    _, previous = self._cache.popitem(last=False)
                    self._cache_size -= previous.data.nbytes + getattr(previous.mask, 'nbytes', 0)
                self._cache[key] = block
                self._cache_size += size
        else:
            self._cache.move_to_end(key)
        value = block[row - br * block_height, col - bc * block_width]
        if bool(getattr(value, 'mask', False)):
            return None
        value = float(value)
        return value if math.isfinite(value) else None

    def enable_comparison_cache(self):
        """Retain exact raw sample batches for this immutable revision only."""
        if self._comparison_samples is None:
            self._comparison_samples = {}
            self._comparison_sample_points = 0

    def _sample_many(self, kind, positions, *, touches=False, towards=None):
        cache = self._comparison_samples
        # Single-point terrain lookups are already inexpensive after 02a/b.
        # Cache bounded multi-point batches, including sided references. Keep
        # the first batches rather than evicting all of them on a second pass.
        weight = len(positions) + (len(towards) if towards is not None else 0)
        if cache is None or len(positions) < 2 or weight > COMPARISON_SAMPLE_POINTS:
            return self._sample_uncached(kind, positions, touches=touches, towards=towards)
        points = tuple(map(tuple, positions))
        references = None if towards is None else tuple(map(tuple, towards))
        key = (kind, touches, points, references)
        if key in cache:
            self.comparison_sample_hits += 1
            return list(cache[key])
        values = self._sample_uncached(kind, positions, touches=touches, towards=towards)
        if (len(cache) < COMPARISON_SAMPLE_ENTRIES and
                self._comparison_sample_points + weight <= COMPARISON_SAMPLE_POINTS and
                all(math.isfinite(x) and math.isfinite(y) for x, y in points) and
                (references is None or all(math.isfinite(x) and math.isfinite(y) for x, y in references))):
            cache[key] = tuple(values)
            self._comparison_sample_points += weight
        return values

    def _sample_uncached(self, kind, positions, *, touches=False, towards=None):
        values = [None] * len(positions)
        pending = set(range(len(positions)))
        indices, transformed, batch = [], [], {}
        for index, entry in enumerate(self.manifest.get(f'{kind}_files', [])):
            if not pending:
                break
            # Pending only shrinks; retain the exact ordered batch until a
            # tile actually resolves one or more points.
            if len(indices) != len(pending):
                indices = sorted(pending)
                transformed = [positions[i] for i in indices]
                if towards is not None:
                    transformed += [towards[i] for i in indices]
                batch.clear()
            pixels = self._candidate_pixels(kind, index, transformed, batch)
            if pixels is None:
                self.sample_batches_rejected += 1
                self.sample_points_rejected += len(indices)
                continue
            width, height = entry['width'], entry['height']
            for offset, (item, (x, y)) in enumerate(zip(indices, pixels)):
                # Do not enumerate cells that cannot possibly be valid,
                # including sided or corner-only contacts. Retain the same
                # tolerance and file priority for all potential hits.
                if x < -PIXEL_EPS or x > width + PIXEL_EPS or y < -PIXEL_EPS or y > height + PIXEL_EPS:
                    self.sample_points_rejected += 1
                    continue
                if towards is not None:
                    ref_x, ref_y = pixels[len(indices) + offset]
                    columns, rows = (_sided_cell(x, ref_x),), (_sided_cell(y, ref_y),)
                else:
                    columns = _touching_cells(x) if touches else (math.floor(x),)
                    rows = _touching_cells(y) if touches else (math.floor(y),)
                cells = [(r, c) for r in rows for c in columns
                         if 0 <= r < entry['height'] and 0 <= c < entry['width']]
                if not cells:
                    continue
                pending.remove(item)  # Fixed file priority; a mask is not a fallback signal.
                sampled = [self._cell(kind, index, r, c) for r, c in cells]
                values[item] = max(sampled) if all(v is not None for v in sampled) else None
        return values

    def _cell_centers(self, index, cells):
        _, crs, transform, _ = self._grid('surface', index)
        xy = [(transform.a * (col + .5) + transform.b * (row + .5) + transform.c,
               transform.d * (col + .5) + transform.e * (row + .5) + transform.f)
              for row, col in cells]
        try:
            lon, lat = self._rio.warp.transform(crs, 'EPSG:4326',
                                               [p[0] for p in xy], [p[1] for p in xy])
        except Exception as exc:
            raise RasterError('geometry_resolution_failed', 'Cannot transform DSM cell interiors') from exc
        return list(zip(lat, lon))

    def sample(self, lat, lon):
        value = self._sample_many('ground', [(lat, lon)])[0]
        if value is None:
            raise RasterError('ground_nodata', 'No valid DEM elevation at this position')
        return value

    def surface_sample(self, lat, lon):
        value = self._sample_many('surface', [(lat, lon)], touches=True)[0]
        if value is None:
            raise RasterError('surface_nodata', 'No valid DSM elevation at this position')
        return value

    def _segments(self, index, position, tolerance, max_depth, max_samples, kind='surface'):
        cache = {}

        def pixels(ts):
            missing = [t for t in ts if t not in cache]
            if len(cache) + len(missing) > max_samples * 4 + 16:
                raise RasterError('computation_limit', 'CRS path subdivision exceeds its budget')
            if missing:
                cache.update(zip(missing, self._pixels(kind, index, [position(t) for t in missing])))
            return [cache[t] for t in ts]

        pixels([0.0, 1.0])
        stack, result = [(0.0, 1.0, 0)], []
        while stack:
            lo, hi, depth = stack.pop()
            fractions = (.25, .5, .75)
            ts = [lo + (hi - lo) * f for f in fractions]
            actual = pixels(ts)
            a, b = cache[lo], cache[hi]
            error = max(abs(point[axis] - (a[axis] + (b[axis] - a[axis]) * f))
                        for point, f in zip(actual, fractions) for axis in (0, 1))
            if error <= tolerance:
                result.append((lo, hi, a, b))
                if len(result) > max_samples:
                    raise RasterError('computation_limit', 'Too many transformed path segments')
            elif depth >= max_depth:
                raise RasterError('geometry_resolution_failed', 'Cannot meet the pixel-space curve tolerance')
            else:
                middle = ts[1]
                stack.append((middle, hi, depth + 1))
                stack.append((lo, middle, depth + 1))
        return result

    def link_samples(self, a, b, lat0, lon0, *, max_samples=4000000,
                     curve_tolerance_cells=.1, max_transform_depth=24, allow_below_surface=False):
        self._link_work_count = 0
        try:
            return self._link_samples(a, b, lat0, lon0, max_samples=max_samples,
                                      curve_tolerance_cells=curve_tolerance_cells,
                                      max_transform_depth=max_transform_depth,
                                      allow_below_surface=allow_below_surface)
        except RasterError as exc:
            exc.context['sample_count'] = max(exc.context.get('sample_count', 0), self._link_work_count)
            if exc.code == 'computation_limit':
                exc.context['sample_count'] = max(exc.context['sample_count'], max_samples)
            raise

    def _link_samples(self, a, b, lat0, lon0, *, max_samples,
                      curve_tolerance_cells, max_transform_depth, allow_below_surface=False):
        if type(max_samples) is not int or max_samples < 3:
            raise ValueError('max_samples must be an integer >= 3')
        if (not isinstance(curve_tolerance_cells, (float, int))
                or not math.isfinite(curve_tolerance_cells) or not 0 < curve_tolerance_cells <= .1):
            raise ValueError('curve_tolerance_cells must be > 0 and <= 0.1')
        if type(max_transform_depth) is not int or not 0 <= max_transform_depth <= 24:
            raise ValueError('max_transform_depth must be an integer in 0..24')
        distance = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
        if not math.isfinite(distance) or distance < 1:
            raise ValueError('Node separation must be >= 1 m')

        def position(t):
            return latlon(a['x'] + (b['x'] - a['x']) * t,
                          a['y'] + (b['y'] - a['y']) * t, lat0, lon0)

        self._link_work_count = 2
        endpoint_ground = self._sample_many('ground', [position(0), position(1)])
        if any(value is None for value in endpoint_ground):
            raise RasterError('ground_nodata', 'A path endpoint has no valid DEM elevation')
        intervals, covered = [], []
        for index, entry in enumerate(self.manifest.get('surface_files', [])):
            if covered == [(0.0, 1.0)]:
                break
            cells = {}
            part_count = 0
            for lo, hi, p0, p1 in self._segments(index, position, curve_tolerance_cells,
                                                max_transform_depth, max_samples):
                for start, end, row, col, contact in _segment_cells(
                        p0, p1, entry['width'], entry['height'], max_samples):
                    t0, t1 = lo + (hi - lo) * start, lo + (hi - lo) * end
                    cells.setdefault((row, col), []).append((t0, t1, contact))
                    part_count += 1
                    self._link_work_count = max(self._link_work_count, 3 * (len(intervals) + len(cells)))
                    if part_count > max_samples * 3:
                        raise RasterError('computation_limit', 'Transformed DSM intervals exceed the work budget',
                                          {'sample_count': part_count})
                    if len(cells) * 3 > max_samples:
                        raise RasterError('computation_limit', 'DSM cells exceed the sample budget')
            this_coverage = []
            for (row, col), parts in cells.items():
                contacts = any(part[2] for part in parts)
                for start, end in _union([(s, e) for s, e, _ in parts]):
                    this_coverage.append((start, end))
                    for s, e in _subtract(start, end, covered):
                        intervals.append((s, e, index, row, col, contacts))
            covered = _union(covered + this_coverage)
            self._link_work_count = max(self._link_work_count, len(intervals) * 3)
            if len(intervals) * 3 > max_samples:
                raise RasterError('computation_limit', 'DSM intervals exceed the sample budget')
        missing = _subtract(0.0, 1.0, covered)
        if missing:
            raise RasterError('surface_outside_coverage' if allow_below_surface else 'surface_nodata', 'DSM coverage does not span the entire path',
                              {'missing_intervals_m': [[s * distance, e * distance] for s, e in missing],
                               'missing_fraction': sum(e - s for s, e in missing)})
        # v2 also divides surface intervals at native ground-grid boundaries.
        # Equal native grids use the existing side-consistent surface traversal.
        ground_events = []
        if self.sampling_algorithm == SAMPLING_V2:
            import bisect
            grid = lambda e: (e['crs'], tuple(e['transform']), e['width'], e['height'])
            if {grid(e) for e in self.manifest['ground_files']} != {grid(e) for e in self.manifest['surface_files']}:
                events = {0., 1.}
                ground_covered = []
                for index, entry in enumerate(self.manifest['ground_files']):
                    for lo, hi, p0, p1 in self._segments(index, position, curve_tolerance_cells,
                                                        max_transform_depth, max_samples, 'ground'):
                        for start, end, row, col, contact in _segment_cells(p0, p1, entry['width'], entry['height'], max_samples):
                            l, r = lo+(hi-lo)*start, lo+(hi-lo)*end
                            events.update((l,r))
                            ground_covered.append((l,r))
                            if len(ground_covered)*3 > max_samples:
                                raise RasterError('computation_limit', 'Ground intervals exceed sample budget')
                missing_ground = _subtract(0., 1., _union(ground_covered))
                if missing_ground:
                    raise RasterError('ground_outside_coverage' if allow_below_surface else 'ground_nodata', 'DEM coverage does not span path',
                                      {'missing_intervals_m': [[l*distance,r*distance] for l,r in missing_ground]})
                ground_events = sorted(events)
                split = []
                for start,end,index,row,col,contact in intervals:
                    if allow_below_surface and start == end:
                        split.append((start,end,index,row,col,contact))
                        continue
                    points = [start] + ground_events[bisect.bisect_right(ground_events,start):bisect.bisect_left(ground_events,end)] + [end]
                    for l,r in zip(points,points[1:]):
                        split.append((l,r,index,row,col,contact))
                        if len(split)*3 > max_samples:
                            raise RasterError('computation_limit','Paired intervals exceed sample budget')
                intervals = split
                self._link_work_count = max(self._link_work_count, len(intervals)*3)
        candidates, invalid = [], []
        boundary_contact = False
        centers = {}
        by_file = {}
        for _, _, index, row, col, _ in intervals:
            by_file.setdefault(index, set()).add((row, col))
        for index, cell_set in by_file.items():
            cells = sorted(cell_set)
            centers.update({(index, row, col): point for (row, col), point
                            in zip(cells, self._cell_centers(index, cells))})
        for start, end, index, row, col, contact in intervals:
            boundary_contact |= contact
            surface = self._cell('surface', index, row, col)
            if surface is None:
                invalid.append((start, end))
                continue
            for t in sorted({start, (start + end) / 2, end}):
                # For a split interval, select the ground cell on the same interior
                # segment for entry/mid/exit, not an unrelated cell across a boundary.
                center = centers[(index, row, col)]
                if ground_events and start != end:
                    midpoint = position((start + end)/2)
                    # A tiny move toward the DSM cell interior resolves shared edges.
                    toward = tuple(m + (c-m)*1e-7 for m,c in zip(midpoint,center))
                    candidates.append((t, surface, toward, toward, start, end))
                else:
                    candidates.append((t, surface, center, position(t), start, end))
        if invalid:
            missing = _union(invalid)
            raise RasterError('surface_nodata', 'A DSM path cell has no valid elevation',
                              {'missing_intervals_m': [[s * distance, e * distance] for s, e in missing],
                               'missing_fraction': sum(e - s for s, e in missing)})
        candidates.sort(key=lambda point: (point[0], point[1]))
        self._link_work_count = max(self._link_work_count, len(candidates))
        grounds = self._sample_many('ground', [point for _, _, _, point, _, _ in candidates],
                                    towards=[center for _, _, center, _, _, _ in candidates])
        if any(value is None for value in grounds):
            raise RasterError('ground_nodata', 'The DEM is missing at a required path sample')
        samples, rounded = [], 0
        obstacle_intervals, obstacle_contacts = [], []
        quality_counts = {'roundoff': 0, 'small': 0, 'warning': 0}
        maximum = 0.
        for (t, surface, _, _, start, end), ground in zip(candidates, grounds):
            effective, classification, difference = classify(ground, surface, self.quality_policy)
            if effective is None:
                raise RasterError('environment_inconsistent', 'DSM elevation is below DEM beyond fixed policy',
                                  {'distance_m': t * distance, 'ground_m': ground, 'surface_m': surface,
                                   'quality_policy': self.quality_policy})
            if classification in quality_counts:
                quality_counts[classification] += 1
                maximum = max(maximum, difference)
                rounded += classification == 'roundoff'
            samples.append((t * distance, ground, effective))
            if allow_below_surface:
                if start == end:
                    obstacle_contacts.append((t * distance, ground, effective))
                elif t == (start + end) / 2:
                    obstacle_intervals.append((start * distance, end * distance, ground, effective))
        endpoint_surface = [max(z for t, _, z in samples if t == target) for target in (0, distance)]
        endpoints = {key: {'ground_m': ground, 'surface_m': surface}
                     for key, ground, surface in zip(('a', 'b'), endpoint_ground, endpoint_surface)}
        for key, node in (('a', a), ('b', b)):
            info = endpoints[key]
            if not allow_below_surface and info['ground_m'] + node['antenna_m'] < info['surface_m']:
                raise RasterError('endpoint_surface_ambiguous', 'An antenna is below the DSM upper surface',
                                  {'endpoint': key, 'endpoints': endpoints, 'sample_count': len(samples)})
        flags = ['boundary_contact'] if boundary_contact else []
        if rounded:
            flags.append('surface_rounding_adjusted')
        if quality_counts['small'] or quality_counts['warning']:
            flags.append('surface_research_clamped')
        return {'distance_m': distance, 'samples': samples, 'endpoints': endpoints,
                **({'obstacle_intervals': obstacle_intervals, 'obstacle_contacts': obstacle_contacts}
                   if allow_below_surface else {}),
                'quality_flags': flags, 'sample_count': len(samples),
                'sampling': {'algorithm': self.sampling_algorithm, 'curve_tolerance_cells': curve_tolerance_cells,
                             **({'quality_policy': self.quality_policy, 'quality_counts': quality_counts,
                                 'max_correction_m': maximum} if self.manifest['schema'] == SCHEMA_V2 else {}),
                             'max_transform_depth': max_transform_depth},
                'provenance': self.snapshot()}
