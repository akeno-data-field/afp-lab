"""Version boundaries stay explicit without optional geospatial dependencies."""
import copy
import unittest
from unittest.mock import patch

from afp_lab.formats import field_document, require_report
from afp_lab.field_config import decode_field_document
from afp_lab.planning_environment import require_legacy_model


class TestFormats(unittest.TestCase):
    def setUp(self):
        self.field = dict(geography=dict(origin_lat=35, origin_lon=138), nodes=[], messages=[],
                          environment=dict(schema='afp-environment-v1', ground=dict(kind='gsi_dem')),
                          propagation=dict(schema='afp-propagation-v1', model_id='fspl-dominant-knife-edge-v1'))

    def test_format_version_and_creator_have_independent_meanings(self):
        document = field_document(self.field)
        document['created_by']['version'] = 'a-future-producer'
        with patch('afp_lab.clutter_p2108.ensure_available', side_effect=AssertionError('no native load')):
            self.assertEqual(decode_field_document(document), self.field)
        for version in (1, 3, True, '2', None):
            with self.subTest(version=version), self.assertRaises(ValueError):
                decode_field_document(dict(document, schema_version=version))
        for change in (dict(format='other'), dict(created_by=None), dict(extra='unrecognized')):
            with self.assertRaises(ValueError):
                decode_field_document(dict(document, **change))

    def test_new_data_cannot_be_disguised_as_unversioned_legacy(self):
        with self.assertRaises(ValueError):
            decode_field_document(self.field)
        legacy = {k: v for k, v in self.field.items() if k not in ('environment', 'propagation')}
        self.assertEqual(decode_field_document(legacy), legacy)
        self.assertEqual(decode_field_document(field_document(legacy)), legacy)
        for missing in ('environment', 'propagation'):
            partial = copy.deepcopy(self.field)
            del partial[missing]
            with self.assertRaisesRegex(ValueError, 'together'):
                decode_field_document(field_document(partial))

    def test_reports_reject_unknown_versions_before_interpretation(self):
        for family in ('afp-coverage', 'afp-radio-comparison', 'afp-network-plan'):
            for version in (1, 2):
                self.assertEqual(require_report(dict(schema=f'{family}-v{version}'), family)['schema'], f'{family}-v{version}')
            with self.assertRaises(ValueError):
                require_report(dict(schema=f'{family}-v3'), family)

    def test_legacy_experiments_reject_active_environment_without_dropping_it(self):
        before = copy.deepcopy(self.field)
        require_legacy_model(self.field)
        self.assertEqual(self.field, before)
        for model in ('surface-dominant-knife-edge-v1', 'terrain-p2108-height-v1'):
            field = copy.deepcopy(self.field)
            field['propagation']['model_id'] = model
            with self.assertRaisesRegex(ValueError, 'does not support'):
                require_legacy_model(field)
