"""Explicit document versions. Producers never determine reader capabilities.

Readers list supported versions; a migration is added only when it is needed.
Unknown formats/versions are rejected before interpreting their payload.
"""
import copy
import json
from . import __version__

FIELD_FORMAT = 'afp-field'
FIELD_VERSION = 2


def producer():
    return dict(application='afp-lab', version=__version__)


def field_payload(document, *, allow_bare=True):
    if not isinstance(document, dict):
        raise ValueError('Field must be a JSON object')
    if 'format' in document or 'schema_version' in document:
        if document.get('format') != FIELD_FORMAT:
            raise ValueError('Unsupported document format; expected afp-field')
        version = document.get('schema_version')
        if type(version) is not int or version != FIELD_VERSION:
            raise ValueError(f'Unsupported afp-field schema version {version!r}; this reader supports 2. Update AFP Lab or use an explicit converter.')
        if set(document) - {'format', 'schema_version', 'created_by', 'data'}:
            raise ValueError('Unknown Field document fields')
        author = document.get('created_by')
        if (not isinstance(author, dict) or set(author) != {'application', 'version'}
                or any(not isinstance(v, str) or not v or len(v) > 100 for v in author.values())):
            raise ValueError('Field created_by requires application and version strings')
        raw = document.get('data')
        if not isinstance(raw, dict) or any(k in raw for k in ('format', 'schema_version', 'schema')):
            raise ValueError('Invalid Field data payload')
    else:
        if 'schema' in document or not allow_bare:
            raise ValueError('Unsupported Field format; use a versioned afp-field document')
        raw = document
    json.dumps(raw, allow_nan=False)
    return copy.deepcopy(raw)


def field_document(config):
    raw = field_payload(config)
    # The environment is the only elevation selection in a current document.
    if 'environment' in raw:
        raw.get('geography', {}).pop('dem_provider', None)
    return dict(format=FIELD_FORMAT, schema_version=FIELD_VERSION,
                created_by=producer(), data=raw)


def require_report(report, family, versions=(1, 2)):
    if not isinstance(report, dict) or report.get('schema') not in {
            f'{family}-v{version}' for version in versions}:
        raise ValueError(f'Unsupported {family} schema; supported versions: {", ".join(map(str, versions))}')
    json.dumps(report, allow_nan=False)
    return report
