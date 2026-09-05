"""Unit checks using artificial arrays only; no study estimates validated here."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import numpy as np
from pipeline_utils import urine_rate, development_cutoff, grouped_folds, binary_metrics


class FrameworkTests(unittest.TestCase):
    def test_units(self):
        self.assertAlmostEqual(urine_rate([1260], [70])[0], 1.)
    def test_invalid_weight(self):
        with self.assertRaises(ValueError): urine_rate([1], [0])
    def test_missing_not_zero(self):
        with self.assertRaises(ValueError): urine_rate([np.nan], [70])
    def test_cutoff(self):
        self.assertEqual(development_cutoff([0,1,2,3,4]), 1.)
    def test_group_separation(self):
        y=np.tile([0,1],100); g=np.repeat(np.arange(100),2); seen=[]
        for train,test in grouped_folds(y,g):
            self.assertFalse(set(g[train]) & set(g[test])); seen.extend(test)
        self.assertEqual(sorted(seen),list(range(len(y))))
    def test_metrics(self):
        m=binary_metrics([0,1],[0,1]); self.assertEqual(m['auroc'],1.)
        self.assertEqual(m['brier_score'],0.)
    def test_bad_probability(self):
        with self.assertRaises(ValueError): binary_metrics([0,1],[.1,1.1])


if __name__=='__main__': unittest.main()
