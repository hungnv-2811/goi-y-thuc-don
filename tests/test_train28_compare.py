import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compare_train28_losses import negative_cases, same_losses

class Train28LossCompareTests(unittest.TestCase):
    def test_equal_loss_vector_and_rejects_four_negative_cases(self):
        values = [3.2965993881, 3.2321596146, 3.1737356186, 3.1042327881]
        self.assertTrue(same_losses(values, list(values)))
        self.assertEqual(negative_cases(values), {
            "first_loss_changed": True,
            "last_loss_changed": True,
            "one_loss_removed": True,
            "order_reversed": True,
        })

    def test_rejects_invalid_or_changed_loss_vectors(self):
        self.assertFalse(same_losses([1.0, 2.0], [1.0, 2.0, 3.0]))
        self.assertFalse(same_losses([1.0], [float("nan")]))
        self.assertFalse(same_losses([], []))

if __name__ == "__main__":
    unittest.main()
