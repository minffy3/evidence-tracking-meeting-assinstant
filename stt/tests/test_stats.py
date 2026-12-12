import unittest

from stt_core.stats import percentile


class PercentileTest(unittest.TestCase):
    def test_nearest_rank(self):
        self.assertEqual(percentile([1, 2, 3, 4, 5], 0.5), 3)
        self.assertEqual(percentile(range(1, 21), 0.95), 19)

    def test_unsorted_input(self):
        self.assertEqual(percentile([5, 1, 4, 2, 3], 0.5), 3)

    def test_single_value_and_extremes(self):
        self.assertEqual(percentile([7], 0.95), 7)
        self.assertEqual(percentile([1, 2, 3], 0.0), 1)
        self.assertEqual(percentile([1, 2, 3], 1.0), 3)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            percentile([], 0.5)


if __name__ == "__main__":
    unittest.main()
