import frappe


def execute():
	if frappe.db.exists("Report", "Sales Invoice with Payment"):
		frappe.delete_doc("Report", "Sales Invoice with Payment", force=True, ignore_permissions=True)
