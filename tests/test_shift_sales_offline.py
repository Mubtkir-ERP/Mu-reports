import importlib
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_frappe_stub(sql_handler, get_all_handler):
    class _Dict(dict):
        __getattr__ = dict.get
        __setattr__ = dict.__setitem__

    frappe_mod = types.ModuleType("frappe")
    frappe_mod._dict = _Dict
    frappe_mod._ = lambda s: s
    frappe_mod.throw = lambda msg, *a: (_ for _ in ()).throw(ValueError(msg))
    frappe_mod.get_cached_value = lambda dt, name, field: "SAR"
    frappe_mod.get_all = get_all_handler
    frappe_mod.db = _Dict(sql=sql_handler)

    utils_mod = types.ModuleType("frappe.utils")
    utils_mod.flt = lambda v: float(v or 0)

    sys.modules["frappe"] = frappe_mod
    sys.modules["frappe.utils"] = utils_mod


class TestShiftSalesReport(unittest.TestCase):
    def setUp(self):
        self.captured_sql = []
        self.mock_rows = []
        self.mock_taxes = []

        def fake_sql(query, params=None, as_dict=False):
            self.captured_sql.append((query, params or {}))
            return [dict(r) for r in self.mock_rows]

        def fake_get_all(doctype, filters=None, fields=None):
            if doctype == "Sales Taxes and Charges":
                return [dict(t) for t in self.mock_taxes]
            return []

        _install_frappe_stub(fake_sql, fake_get_all)
        from mu_reports.mu_reports.report.shift_sales import shift_sales

        self.mod = importlib.reload(shift_sales)

    def test_columns_and_totals_with_returns_and_item_wise_tax(self):
        self.mock_rows = [
            {
                "row_name": "ROW-1",
                "parent": "SINV-001",
                "item_code": "ITEM-A",
                "qty": 2,
                "base_net_amount": 100.0,
                "doc_base_net_total": 150.0,
                "doc_base_total_taxes": 22.5,
                "group_key": "ITEM-A",
                "group_name": "Grilled Chicken",
            },
            {
                "row_name": "ROW-2",
                "parent": "SINV-001",
                "item_code": "ITEM-B",
                "qty": 1,
                "base_net_amount": 50.0,
                "doc_base_net_total": 150.0,
                "doc_base_total_taxes": 22.5,
                "group_key": "ITEM-B",
                "group_name": "Delivery Service",
            },
            {
                "row_name": "ROW-3",
                "parent": "SINV-RET-001",
                "item_code": "ITEM-A",
                "qty": -1,
                "base_net_amount": -50.0,
                "doc_base_net_total": -50.0,
                "doc_base_total_taxes": -7.5,
                "group_key": "ITEM-A",
                "group_name": "Grilled Chicken",
            },
        ]
        self.mock_taxes = [
            {
                "parent": "SINV-001",
                "item_wise_tax_detail": json.dumps(
                    {
                        "ITEM-A": [15.0, 15.0],
                        "ITEM-B": [15.0, 7.5],
                    }
                ),
            },
            {
                "parent": "SINV-RET-001",
                "item_wise_tax_detail": json.dumps({"ITEM-A": [15.0, -7.5]}),
            },
        ]

        columns, data = self.mod.execute(
            {
                "company": "Test Co",
                "from_date": "2026-11-26",
                "to_date": "2026-11-27",
                "from_time": "16:00:00",
                "to_time": "02:00:00",
                "pos_profile": "Main POS",
                "doc_type": "Sales Invoice",
                "tree_type": "Item",
            }
        )

        self.assertEqual(
            [c["fieldname"] for c in columns],
            ["entity_name", "qty", "net_amount", "tax_amount", "total_amount"],
        )
        self.assertEqual(len(data), 2)

        by_name = {d["entity_name"]: d for d in data}
        self.assertAlmostEqual(by_name["Grilled Chicken"]["qty"], 1.0)
        self.assertAlmostEqual(by_name["Grilled Chicken"]["net_amount"], 50.0)
        self.assertAlmostEqual(by_name["Grilled Chicken"]["tax_amount"], 7.5)
        self.assertAlmostEqual(by_name["Grilled Chicken"]["total_amount"], 57.5)

        self.assertAlmostEqual(by_name["Delivery Service"]["qty"], 1.0)
        self.assertAlmostEqual(by_name["Delivery Service"]["net_amount"], 50.0)
        self.assertAlmostEqual(by_name["Delivery Service"]["tax_amount"], 7.5)
        self.assertAlmostEqual(by_name["Delivery Service"]["total_amount"], 57.5)

        sql_query, sql_params = self.captured_sql[0]
        self.assertIn("`tabSales Invoice`", sql_query)
        self.assertNotIn("POS Invoice", sql_query)
        self.assertIn("TIMESTAMP(doc.posting_date, doc.posting_time)", sql_query)
        self.assertIn("doc.pos_profile = %(pos_profile)s", sql_query)
        self.assertEqual(sql_params["from_time"], "16:00:00")
        self.assertEqual(sql_params["to_time"], "02:00:00")

    def test_row_name_tax_detail_and_proportional_fallback(self):
        self.mock_rows = [
            {
                "row_name": "ROW-10",
                "parent": "SINV-010",
                "item_code": "ITEM-X",
                "qty": 1,
                "base_net_amount": 100.0,
                "doc_base_net_total": 100.0,
                "doc_base_total_taxes": 15.0,
                "group_key": "CG-1",
                "group_name": "Retail",
            },
            {
                "row_name": "ROW-20",
                "parent": "SINV-020",
                "item_code": "ITEM-Y",
                "qty": 2,
                "base_net_amount": 200.0,
                "doc_base_net_total": 200.0,
                "doc_base_total_taxes": 30.0,
                "group_key": "CG-1",
                "group_name": "Retail",
            },
        ]
        # SINV-010 uses row_name keys; SINV-020 has no item_wise_tax_detail (uses fallback)
        self.mock_taxes = [
            {
                "parent": "SINV-010",
                "item_wise_tax_detail": json.dumps({"ROW-10": [15.0, 15.0]}),
            }
        ]

        _, data = self.mod.execute(
            {
                "company": "Test Co",
                "from_date": "2026-11-26",
                "to_date": "2026-11-26",
                "tree_type": "Customer Group",
            }
        )

        self.assertEqual(len(data), 1)
        self.assertAlmostEqual(data[0]["net_amount"], 300.0)
        self.assertAlmostEqual(data[0]["tax_amount"], 45.0)
        self.assertAlmostEqual(data[0]["total_amount"], 345.0)

    def test_sales_order_and_delivery_note_queries(self):
        for dt in ("Sales Order", "Delivery Note"):
            self.captured_sql.clear()
            self.mod.execute(
                {
                    "company": "Test Co",
                    "from_date": "2026-11-26",
                    "to_date": "2026-11-26",
                    "doc_type": dt,
                    "tree_type": "Territory",
                    "item": "ITEM-A",
                    "entity": "Saudi Arabia",
                }
            )
            sql_query, sql_params = self.captured_sql[0]
            self.assertIn(f"`tab{dt}`", sql_query)
            self.assertIn("item_row.item_code = %(item)s", sql_query)
            self.assertIn("doc.territory = %(entity)s", sql_query)
            if dt == "Sales Order":
                self.assertIn("doc.transaction_date BETWEEN", sql_query)
            else:
                self.assertIn("TIMESTAMP(doc.posting_date, doc.posting_time)", sql_query)
            self.assertEqual(sql_params["item"], "ITEM-A")
            self.assertEqual(sql_params["entity"], "Saudi Arabia")

    def test_invalid_filters_raise(self):
        with self.assertRaises(ValueError):
            self.mod.execute({"from_date": "2026-11-26", "to_date": "2026-11-26"})
        with self.assertRaises(ValueError):
            self.mod.execute(
                {
                    "company": "Test Co",
                    "from_date": "2026-11-27",
                    "to_date": "2026-11-26",
                }
            )
        with self.assertRaises(ValueError):
            self.mod.execute(
                {
                    "company": "Test Co",
                    "from_date": "2026-11-26",
                    "to_date": "2026-11-26",
                    "doc_type": "POS Invoice",
                }
            )


class TestPosWorkspacePatch(unittest.TestCase):
    def test_replaces_sales_analytics_only_in_pos_workspace(self):
        class _Dict(dict):
            __getattr__ = dict.get
            __setattr__ = dict.__setitem__

        saved_docs = []

        class FakeWorkspace(_Dict):
            def __init__(self, **kw):
                super().__init__(**kw)
                self.flags = _Dict()

            def append(self, table, row):
                self.setdefault(table, []).append(_Dict(row))

            def save(self, ignore_permissions=False):
                saved_docs.append(self)

        pos_ws = FakeWorkspace(
            name="Retail",
            title="POS",
            label="POS",
            shortcuts=[
                _Dict(type="DocType", link_to="POS Invoice", label="POS Invoice"),
                _Dict(type="Report", link_to="Sales Analytics", label="Sales Analytics"),
            ],
            content=json.dumps(
                [
                    {"id": "1", "type": "shortcut", "data": {"shortcut_name": "POS Invoice", "col": 3}},
                    {"id": "2", "type": "shortcut", "data": {"shortcut_name": "Sales Analytics", "col": 3}},
                ]
            ),
        )
        selling_ws = FakeWorkspace(
            name="Selling",
            title="Selling",
            label="Selling",
            shortcuts=[
                _Dict(type="Report", link_to="Sales Analytics", label="Sales Analytics"),
            ],
            content=json.dumps(
                [
                    {"id": "3", "type": "shortcut", "data": {"shortcut_name": "Sales Analytics", "col": 3}},
                ]
            ),
        )
        docs = {"Retail": pos_ws, "Selling": selling_ws}

        frappe_mod = types.ModuleType("frappe")
        frappe_mod._dict = _Dict
        frappe_mod.generate_hash = lambda length=10: "abcd123456"[:length]
        frappe_mod.db = _Dict(exists=lambda dt, name: dt == "Report" and name == "Shift Sales")
        frappe_mod.get_all = lambda dt, fields=None: [
            {"name": "Retail", "title": "POS", "label": "POS"},
            {"name": "Selling", "title": "Selling", "label": "Selling"},
        ]
        frappe_mod.get_doc = lambda dt, name: docs[name]
        sys.modules["frappe"] = frappe_mod

        from mu_reports.patches import replace_sales_analytics_in_pos_workspace

        importlib.reload(replace_sales_analytics_in_pos_workspace)
        replace_sales_analytics_in_pos_workspace.execute()

        self.assertEqual(len(saved_docs), 1)
        self.assertEqual(saved_docs[0].name, "Retail")
        self.assertEqual(pos_ws.shortcuts[1].link_to, "Shift Sales")
        self.assertEqual(pos_ws.shortcuts[1].label, "Shift Sales")

        content_blocks = json.loads(pos_ws.content)
        self.assertEqual(content_blocks[1]["data"]["shortcut_name"], "Shift Sales")
        self.assertEqual(selling_ws.shortcuts[0].link_to, "Sales Analytics")


if __name__ == "__main__":
    unittest.main()
