"""Adapter contracts and NTIA official numerical data (synthetic, not RF tests)."""
import math
import unittest
from unittest.mock import patch

from afp_lab import clutter_p2108 as model
from afp_lab.environment import EnvironmentError


def clutter(kind='DENSE_URBAN', height=20, width=27):
    return {'type': kind, 'reference_height_m': height, 'street_width_m': width,
            'basis': 'standard_default', 'note': ''}


class ClutterAdapterTests(unittest.TestCase):
    def test_unsupported_and_nonfinite_frequency_never_reaches_native_code(self):
        with patch.object(model, '_load_backend', side_effect=AssertionError('native called')):
            for f in (29.999, 3000.001, float('nan'), float('inf'), True):
                with self.subTest(f=f), self.assertRaises(EnvironmentError) as caught:
                    model.height_gain(f, 2, clutter())
                self.assertEqual(caught.exception.code, 'model_out_of_range')

    def test_invalid_class_rejected_even_when_height_exceeds_reference(self):
        with patch.object(model, '_load_backend', side_effect=AssertionError('native called')):
            with self.assertRaises(EnvironmentError):
                model.height_gain(1000, 100, clutter('NOT_A_CLASS'))

    def test_height_and_context_must_be_valid_before_native_load(self):
        with patch.object(model, '_load_backend', side_effect=AssertionError('native called')):
            for height in (0, -1, float('nan'), True):
                with self.subTest(height=height), self.assertRaises(EnvironmentError):
                    model.height_gain(1000, height, clutter())
            with self.assertRaises(EnvironmentError) as caught:
                model.height_gain(1000, 2, None)
            self.assertEqual(caught.exception.code, 'clutter_context_missing')

    def test_missing_native_library_does_not_trigger_an_equation_fallback(self):
        model._load_backend.cache_clear()
        with patch.object(model.importlib, 'import_module', side_effect=ImportError('absent')):
            with self.assertRaises(EnvironmentError) as caught:
                model.height_gain(1000, 30, clutter())
        self.assertEqual(caught.exception.code, 'dependency_unavailable')

    def test_api_enum_mapping_and_mhz_conversion_are_explicit(self):
        class Enums:
            DenseUrban = 6
        class Backend:
            ClutterType = Enums
            calls = []
            @staticmethod
            def HeightGainTerminalCorrectionModel(*args):
                Backend.calls.append(args)
                return 1.25
        with patch.object(model, '_load_backend', return_value=(Backend, {})):
            self.assertEqual(model.height_gain(923, 2, clutter()), 1.25)
        self.assertEqual(Backend.calls, [(.923, 2., 27., 20., 6)])

    def test_nonfinite_and_negative_native_results_fail(self):
        class Enums:
            DenseUrban = 6
        class Backend:
            ClutterType = Enums
        for result in (-1, float('nan'), float('inf')):
            Backend.HeightGainTerminalCorrectionModel = staticmethod(lambda *args: result)
            with self.subTest(result=result), patch.object(model, '_load_backend', return_value=(Backend, {})):
                with self.assertRaises(EnvironmentError) as caught:
                    model.height_gain(1000, 2, clutter())
                self.assertEqual(caught.exception.code, 'model_calculation_failed')


class NativeClutterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.provenance = model.ensure_available()
        except EnvironmentError as exc:
            if exc.code == 'dependency_unavailable':
                raise unittest.SkipTest('Optional proplib-p2108 native library is unavailable') from exc
            raise

    def test_official_ntia_height_gain_vectors(self):
        # Selected numeric fixtures from NTIA/p2108-test-data, public-service
        # software/data by NTIA employees, with the repository's acknowledgement.
        # https://github.com/NTIA/p2108-test-data/blob/
        # 8a8497da1ce996d00ba6f291079117c5098b8ded/HeightGainTerminalCorrectionModelTestData.csv
        # The official CSV reports one decimal; do not invent more precision.
        cases = [
            (1500, 2, 27, 10, 'WATER_SEA', 16.0),
            (1500, 2, 27, 10, 'OPEN_RURAL', 16.0),
            (1500, 2, 27, 10, 'SUBURBAN', 20.5),
            (1500, 2, 27, 15, 'URBAN', 24.5),
            (1500, 2, 27, 15, 'TREES_FOREST', 24.5),
            (1500, 2, 27, 20, 'DENSE_URBAN', 27.1),
            (3000, 3, 15, 15, 'DENSE_URBAN', 29.0),
            (30, 2.1, 24.5, 9.8, 'SUBURBAN', 5.7),
            (1700, 30, 24.5, 9.8, 'SUBURBAN', 0.0),
        ]
        for frequency, height, width, reference, kind, expected in cases:
            with self.subTest(kind=kind, frequency=frequency, height=height):
                value = model.height_gain(frequency, height, clutter(kind, reference, width))
                self.assertAlmostEqual(value, expected, delta=.05)

    def test_degree_angle_from_native_source_resolves_stale_wiki_example(self):
        # The NTIA Python wiki example asserts 8.769394... for this input.
        # The v1.1 C++ source and the recommendation explicitly use degrees for
        # theta_clut. Independently evaluate that expression as a regression
        # oracle here; production always calls NTIA and has no formula fallback.
        # https://github.com/NTIA/p2108/blob/v1.1/src/HeightGainTerminalCorrectionModel.cpp
        difference = 20 - 1.5
        angle_degrees = math.degrees(math.atan(difference / 27))
        nu = .342 * math.sqrt(difference * angle_degrees)
        expected = 6.9 + 20 * math.log10(math.hypot(nu - .1, 1) + nu - .1) - 6.03
        self.assertAlmostEqual(model.height_gain(1000, 1.5, clutter()), expected, places=10)

    def test_clutter_reference_boundary_and_open_rural_width(self):
        for kind in model.ENUM_NAMES:
            with self.subTest(kind=kind):
                self.assertEqual(model.height_gain(923, 20, clutter(kind)), 0.0)
                self.assertEqual(model.height_gain(923, 21, clutter(kind)), 0.0)
                self.assertGreaterEqual(model.height_gain(923, 19.999, clutter(kind)), 0.0)
        self.assertEqual(model.height_gain(923, 2, clutter('OPEN_RURAL', 10, 5)),
                         model.height_gain(923, 2, clutter('OPEN_RURAL', 10, 100)))

    def test_native_identity_is_saved_without_exposing_local_path(self):
        self.assertEqual(self.provenance['package_version'], '1.1.0')
        self.assertEqual(self.provenance['section'], '3.1')
        self.assertEqual(len(self.provenance['native_sha256']), 64)
        self.assertNotIn('/', self.provenance['native_library'])


if __name__ == '__main__':
    unittest.main()
