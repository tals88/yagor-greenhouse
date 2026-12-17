"""Tests for recognising Priority delivery-note numbers in sheet col J."""
import unittest

from lib.sheet import is_loaded_docno, parse_orders


class IsLoadedDocnoTest(unittest.TestCase):
    def test_old_sh_pattern_is_loaded(self):
        self.assertTrue(is_loaded_docno("SH2630002668"))

    def test_new_temporary_t_pattern_is_loaded(self):
        self.assertTrue(is_loaded_docno("T123"))

    def test_surrounding_whitespace_is_ignored(self):
        self.assertTrue(is_loaded_docno("  T123 "))

    def test_empty_is_not_loaded(self):
        self.assertFalse(is_loaded_docno(""))

    def test_dry_run_placeholder_is_not_loaded(self):
        self.assertFalse(is_loaded_docno("DRY-0001"))

    def test_word_starting_with_t_is_not_loaded(self):
        self.assertFalse(is_loaded_docno("TEST"))


def _row(docno: str) -> list[str]:
    # A..M: order, warehouse, customer, timestamp, qty, F, product, pack, I, J(docno)
    return ["1001", "אלוני השרון", "שופרסל", "26-4-26T6:17:33:0Z", "5", "",
            "0425 תירס לבן", "קרטון", "", docno, "", "", ""]


class ParseOrdersDocnoTest(unittest.TestCase):
    def test_t_docno_row_is_existing_not_reprocessed(self):
        orders, existing = parse_orders([_row("T123")])
        self.assertEqual(orders, [])
        self.assertIn("T123", existing.values())

    def test_sh_docno_row_is_existing_not_reprocessed(self):
        orders, existing = parse_orders([_row("SH2630002668")])
        self.assertEqual(orders, [])
        self.assertIn("SH2630002668", existing.values())

    def test_empty_docno_row_is_pending(self):
        orders, existing = parse_orders([_row("")])
        self.assertEqual(len(orders), 1)
        self.assertEqual(existing, {})


if __name__ == "__main__":
    unittest.main()
