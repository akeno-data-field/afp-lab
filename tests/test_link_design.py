"""Pure height-search tests: no DEM, native dependencies or networking required."""
import unittest
from afp_lab.link_design import candidate_heights, search_spec, evaluate_candidates, summarize


def spec(low=5, high=10, step=.5, margin=10):
    return dict(min_m=low, max_m=high, step_m=step, target_margin_db=margin)


class LinkDesignSearchTests(unittest.TestCase):
    def test_decimal_and_inclusive_upper_bound(self):
        self.assertEqual(candidate_heights(search_spec(spec(5, 6.1, .5))), [5., 5.5, 6., 6.1])
        self.assertEqual(candidate_heights(search_spec(spec(.1, .3, .1))), [.1, .2, .3])
        self.assertEqual(candidate_heights(search_spec(spec(100, 100, .5))), [100.])

    def test_bounds_and_work_limit(self):
        for value in [spec(0),spec(5,4),spec(5,10,0),spec(5,101),spec(.1,100,.1),spec(margin=41),spec(step=float('nan')),spec(low=True)]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                search_spec(value)

    def test_nonmonotonic_and_extra_baseline(self):
        margins = {5.: -4, 6.: 10, 7.: -1, 8.: 12, 9.: 4, 10.: 3, 4.: -8}
        progress=[];calls=[]
        def evaluate(h):
            calls.append(h)
            return dict(state='ok', margin_db=margins[h])
        r=evaluate_candidates(spec(5,10,1),4,evaluate,lambda done,total:progress.append((done,total)))
        self.assertEqual(calls,[5,6,7,8,9,10,4])
        self.assertEqual(r['summary']['minimum_height_m'],6.)
        self.assertEqual(r['summary']['best_height_m'],8.)
        self.assertEqual(r['baseline']['margin_db'],-8)
        self.assertEqual(progress[-1],(7,7))

    def test_unknown_is_not_failure(self):
        rows=[dict(height_m=5,state='unknown',reason='endpoint_surface_ambiguous'),dict(height_m=6,state='ok',margin_db=8)]
        self.assertEqual(summarize(rows,10)['state'],'indeterminate')
        self.assertEqual(summarize(rows[1:],10)['state'],'not_met')
        rows.append(dict(height_m=7,state='ok',margin_db=11))
        summary=summarize(rows,10)
        self.assertEqual(summary['state'],'met')
        self.assertEqual(summary['lower_unknown_count'],1)
        self.assertEqual(summary['minimum_height_m'],7)

    def test_baseline_not_duplicated(self):
        calls=[]
        def evaluate(h):
            calls.append(h);return dict(state='ok',margin_db=h)
        r=evaluate_candidates(spec(5,6,.5,5),5.5,evaluate)
        self.assertEqual(calls,[5,5.5,6])
        self.assertEqual(r['baseline']['height_m'],5.5)
        self.assertIsNot(r['baseline'],r['candidates'][1])

if __name__=='__main__':unittest.main()
