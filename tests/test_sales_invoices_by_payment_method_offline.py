import importlib
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORT_DIR = ROOT / "mu_reports" / "mu_reports" / "report" / "sales_invoices_by_payment_method"


def _install_frappe_stub(sql_handler):
    class _Dict(dict):
        __getattr__ = dict.get
        __setattr__ = dict.__setitem__

    frappe_mod = types.ModuleType("frappe")
    frappe_mod._dict = _Dict
    frappe_mod._ = lambda s: s
    frappe_mod.scrub = lambda txt: str(txt).replace(" ", "_").replace("-", "_").lower()
    frappe_mod.db = _Dict(sql=sql_handler)

    sys.modules["frappe"] = frappe_mod


class TestSalesInvoicesByPaymentMethodReport(unittest.TestCase):
    def setUp(self):
        self.captured_sql = []
        self.enabled_modes = ["تحويل", "كاش", "كيتا", "مدى / فيزا"]
        self.invoice_payment_modes = ["تحويل", "كاش", "مدى / فيزا"]
        self.pos_profile_modes = ["كاش", "مدى / فيزا", "تحويل", "كيتا"]
        self.mock_invoices = []
        self.mock_payments = []

        def fake_sql(query, params=None, as_dict=False, as_list=False):
            self.captured_sql.append((query, params or {}))
            if "FROM `tabMode of Payment`" in query:
                combined = sorted(set(self.enabled_modes) | set(self.invoice_payment_modes))
                return [[m] for m in combined] if as_list else [{"mode_of_payment": m} for m in combined]
            if "FROM `tabPOS Payment Method`" in query:
                return [[m] for m in self.pos_profile_modes] if as_list else [{"mode_of_payment": m} for m in self.pos_profile_modes]
            if "FROM\n            `tabSales Invoice` si" in query or "`tabSales Invoice` si" in query:
                return [sys.modules["frappe"]._dict(r) for r in self.mock_invoices]
            if "`tabSales Invoice Payment` sip" in query and "sip.parent IN" in query:
                return [sys.modules["frappe"]._dict(p) for p in self.mock_payments]
            return []

        _install_frappe_stub(fake_sql)
        from mu_reports.mu_reports.report.sales_invoices_by_payment_method import (
            sales_invoices_by_payment_method,
        )

        self.mod = importlib.reload(sales_invoices_by_payment_method)

    def test_new_enabled_mode_of_payment_appears_without_pos_profile_filter(self):
        modes = self.mod.get_payment_modes({})
        mode_names = [m["mode"] for m in modes]

        self.assertIn("كيتا", mode_names)
        self.assertEqual(mode_names, ["تحويل", "كاش", "كيتا", "مدى / فيزا"])

        mode_queries = [q for q, _ in self.captured_sql if "`tabMode of Payment`" in q]
        self.assertEqual(len(mode_queries), 1)
        self.assertIn("mop.enabled = 1", mode_queries[0])
        self.assertIn("UNION", mode_queries[0])
        self.assertIn("`tabSales Invoice Payment`", mode_queries[0])

    def test_pos_profile_filter_uses_pos_payment_method(self):
        modes = self.mod.get_payment_modes({"pos_profile": "الوردية"})
        mode_names = [m["mode"] for m in modes]

        self.assertEqual(mode_names, ["كاش", "مدى / فيزا", "تحويل", "كيتا"])
        pos_queries = [p for q, p in self.captured_sql if "`tabPOS Payment Method`" in q]
        self.assertEqual(pos_queries, [{"pos_profile": "الوردية"}])

    def test_execute_includes_new_payment_column_and_values(self):
        self.mock_invoices = [
            {
                "sales_invoice": "SINV-001",
                "posting_date": "2026-12-21",
                "posting_time": "12:00:00",
                "customer": "CUST-1",
                "customer_name": "عميل نقدي",
                "pos_profile": "الوردية",
                "net_total": 20.0,
                "total_taxes_and_charges": 3.0,
                "grand_total": 23.0,
                "outstanding_amount": 0.0,
                "is_return": 0,
                "status": "Paid",
            }
        ]
        self.mock_payments = [
            {"invoice": "SINV-001", "mode_of_payment": "مدى / فيزا", "amount": 23.0},
        ]

        columns, data = self.mod.execute({})
        col_labels = [c["label"] for c in columns]

        self.assertIn("كيتا", col_labels)
        self.assertIn("مدى / فيزا", col_labels)
        self.assertEqual(len(data), 1)

    def test_mode_of_payment_filter_limits_columns_and_sql_conditions(self):
        modes = self.mod.get_payment_modes({"mode_of_payment": "كيتا"})
        self.assertEqual([m["mode"] for m in modes], ["كيتا"])

        modes_with_profile = self.mod.get_payment_modes(
            {"pos_profile": "الوردية", "mode_of_payment": "كيتا"}
        )
        self.assertEqual([m["mode"] for m in modes_with_profile], ["كيتا"])

        cond = self.mod.get_conditions({"mode_of_payment": "كيتا"})
        self.assertIn("`tabSales Invoice Payment` sip_filter", cond)
        self.assertIn("sip_filter.mode_of_payment = %(mode_of_payment)s", cond)
        self.assertIn("sip_filter.amount != 0", cond)

    def test_report_metadata_and_js_filters_renamed(self):
        meta = json.loads((REPORT_DIR / "sales_invoices_by_payment_method.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["name"], "Sales Invoices by Payment Method")
        self.assertEqual(meta["report_name"], "Sales Invoices by Payment Method")
        filter_names = [f["fieldname"] for f in meta["filters"]]
        self.assertIn("mode_of_payment", filter_names)

        js_text = (REPORT_DIR / "sales_invoices_by_payment_method.js").read_text(encoding="utf-8")
        self.assertIn('frappe.query_reports["Sales Invoices by Payment Method"]', js_text)
        self.assertIn('fieldname: "mode_of_payment"', js_text)


if __name__ == "__main__":
    unittest.main()
