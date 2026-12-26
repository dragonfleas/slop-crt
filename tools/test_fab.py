import io
import os
import re
import unittest

import fab


class BillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bills = {board: fab.Bill(board) for board in fab.BOARDS}

    def test_every_fitted_part_has_a_manufacturer_a_part_number_and_a_digikey_number(self):
        for board, bill in self.bills.items():
            with self.subTest(board=board):
                self.assertEqual([row["refs"] for row in bill.incomplete], [])
                self.assertGreater(len(bill.parts), 20)

    def test_every_part_of_the_schematic_is_in_one_group(self):
        for board, bill in self.bills.items():
            netlist = fab.kicad.export_netlist(fab.path(board, ".kicad_sch"))
            with self.subTest(board=board):
                self.assertEqual(sorted(bill.references()), sorted(netlist.components))

    def test_one_part_number_has_one_digikey_number(self):
        for board, bill in self.bills.items():
            numbers = {}
            for row in bill.parts:
                numbers.setdefault(row["mpn"], set()).add(row["digikey"])
            with self.subTest(board=board):
                self.assertEqual({mpn: found for mpn, found in numbers.items() if len(found) > 1}, {})

    def test_notes_and_accessories_name_parts_of_the_board(self):
        for board, bill in self.bills.items():
            known = set(bill.references())
            named = [ref for refs in bill.ordering.get("notes", {}) for ref in refs.split()]
            named += [ref for extra in bill.accessories() for ref in extra["for"].split()]
            named += list(bill.ordering.get("elsewhere", {}))
            with self.subTest(board=board):
                self.assertEqual([ref for ref in named if ref not in known], [])

    def test_order_adds_the_accessories_and_scales_with_the_number_of_boards(self):
        for board, bill in self.bills.items():
            one = {number: quantity for quantity, number, _, _ in bill.order()}
            three = {number: quantity for quantity, number, _, _ in bill.order(3)}
            fitted = sum(row["quantity"] for row in bill.parts)
            extras = sum(extra["quantity"] for extra in bill.accessories())
            once = {extra["digikey"] for extra in bill.accessories() if extra.get("once")}
            with self.subTest(board=board):
                self.assertEqual(sum(one.values()), fitted + extras)
                self.assertEqual(three, {number: quantity * (1 if number in once else 3) for number, quantity in one.items()})

    def test_bill_of_materials_file_is_current(self):
        for board, bill in self.bills.items():
            with io.open(os.path.join(fab.ROOT, board, "BOM.md"), encoding="utf-8") as f:
                written = f.read()
            with self.subTest(board=board):
                self.assertEqual(written, bill.markdown())

    def test_readme_names_the_revision_of_the_bill(self):
        for board, bill in self.bills.items():
            with io.open(os.path.join(fab.ROOT, board, "README.md"), encoding="utf-8") as f:
                readme = f.read()
            with self.subTest(board=board):
                self.assertRegex(readme, r"revision (is )?%s\b" % re.escape(bill.ordering["revision"]))


class GateTests(unittest.TestCase):
    def test_boards_pass_the_checks_that_come_before_an_export(self):
        for board in fab.BOARDS:
            with self.subTest(board=board):
                self.assertEqual(fab.check(board), [])


if __name__ == "__main__":
    unittest.main()
