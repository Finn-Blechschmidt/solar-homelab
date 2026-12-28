import unittest
from pathlib import Path

INVENTORY = Path(__file__).parents[2] / "ansible" / "inventory"


class InventoryOrder(unittest.TestCase):
    def test_local_values_win(self):
        """Ansible reads the files of a directory in alphabetical order, the last one wins."""
        examples = list(INVENTORY.glob("*/*/local.yml.example"))
        self.assertTrue(examples)
        for example in examples:
            for path in example.parent.glob("*.yml"):
                self.assertLessEqual(path.name, "local.yml", path)


if __name__ == "__main__":
    unittest.main()
