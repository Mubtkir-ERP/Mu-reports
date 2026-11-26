# Copyright (c) 2026, Mu Reports and contributors
# For license information, please see license.txt

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt

ALLOWED_DOC_TYPES = ("Sales Invoice", "Sales Order", "Delivery Note")

TREE_TYPE_CONFIG = {
	"Item": {
		"label": "Item",
		"key_expr": "item_row.item_code",
		"name_expr": "COALESCE(NULLIF(item_row.item_name, ''), item_row.item_code)",
		"filter_expr": "item_row.item_code",
	},
	"Item Group": {
		"label": "Item Group",
		"key_expr": "COALESCE(NULLIF(item_row.item_group, ''), 'Unspecified')",
		"name_expr": "COALESCE(NULLIF(item_row.item_group, ''), 'Unspecified')",
		"filter_expr": "item_row.item_group",
	},
	"Customer": {
		"label": "Customer",
		"key_expr": "doc.customer",
		"name_expr": "COALESCE(NULLIF(doc.customer_name, ''), doc.customer)",
		"filter_expr": "doc.customer",
	},
	"Customer Group": {
		"label": "Customer Group",
		"key_expr": "COALESCE(NULLIF(doc.customer_group, ''), 'Unspecified')",
		"name_expr": "COALESCE(NULLIF(doc.customer_group, ''), 'Unspecified')",
		"filter_expr": "doc.customer_group",
	},
	"Cost Center": {
		"label": "Cost Center",
		"key_expr": "COALESCE(NULLIF(item_row.cost_center, ''), NULLIF(doc.cost_center, ''), 'Unspecified')",
		"name_expr": "COALESCE(NULLIF(item_row.cost_center, ''), NULLIF(doc.cost_center, ''), 'Unspecified')",
		"filter_expr": "COALESCE(NULLIF(item_row.cost_center, ''), doc.cost_center)",
	},
	"Project": {
		"label": "Project",
		"key_expr": "COALESCE(NULLIF(item_row.project, ''), NULLIF(doc.project, ''), 'Unspecified')",
		"name_expr": "COALESCE(NULLIF(item_row.project, ''), NULLIF(doc.project, ''), 'Unspecified')",
		"filter_expr": "COALESCE(NULLIF(item_row.project, ''), doc.project)",
	},
	"Territory": {
		"label": "Territory",
		"key_expr": "COALESCE(NULLIF(doc.territory, ''), 'Unspecified')",
		"name_expr": "COALESCE(NULLIF(doc.territory, ''), 'Unspecified')",
		"filter_expr": "doc.territory",
	},
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)

	columns = get_columns(filters)
	data = get_data(filters)
	return columns, data


def validate_filters(filters):
	if not filters.get("company"):
		frappe.throw(_("Company is required"))
	if not filters.get("from_date") or not filters.get("to_date"):
		frappe.throw(_("From Date and To Date are required"))
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be greater than To Date"))

	doc_type = filters.get("doc_type") or "Sales Invoice"
	if doc_type not in ALLOWED_DOC_TYPES:
		frappe.throw(_("Invalid Order Type: {0}").format(doc_type))
	filters.doc_type = doc_type

	tree_type = filters.get("tree_type") or "Item"
	if tree_type not in TREE_TYPE_CONFIG:
		frappe.throw(_("Invalid Type: {0}").format(tree_type))
	filters.tree_type = tree_type


def get_columns(filters):
	company_currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	type_label = _(TREE_TYPE_CONFIG[filters.tree_type]["label"])

	return [
		{
			"fieldname": "entity_name",
			"label": type_label,
			"fieldtype": "Data",
			"width": 240,
		},
		{
			"fieldname": "qty",
			"label": _("Qty"),
			"fieldtype": "Float",
			"width": 120,
		},
		{
			"fieldname": "net_amount",
			"label": _("Amount"),
			"fieldtype": "Currency",
			"options": company_currency,
			"width": 140,
		},
		{
			"fieldname": "tax_amount",
			"label": _("Tax"),
			"fieldtype": "Currency",
			"options": company_currency,
			"width": 140,
		},
		{
			"fieldname": "total_amount",
			"label": _("Total"),
			"fieldtype": "Currency",
			"options": company_currency,
			"width": 150,
		},
	]


def get_data(filters):
	rows = fetch_item_rows(filters)
	if not rows:
		return []

	doc_names = list({row["parent"] for row in rows})
	tax_details_by_doc = fetch_tax_details(filters.doc_type, doc_names)
	allocate_item_taxes(rows, tax_details_by_doc)

	grouped = {}
	for row in rows:
		key = row["group_key"] or "Unspecified"
		display_name = row["group_name"] or _("Unspecified")
		if key == "Unspecified":
			display_name = _("Unspecified")

		if key not in grouped:
			grouped[key] = {
				"entity_name": display_name,
				"qty": 0.0,
				"net_amount": 0.0,
				"tax_amount": 0.0,
				"total_amount": 0.0,
			}

		net = flt(row["base_net_amount"])
		tax = flt(row["allocated_tax"])
		grouped[key]["qty"] += flt(row["qty"])
		grouped[key]["net_amount"] += net
		grouped[key]["tax_amount"] += tax
		grouped[key]["total_amount"] += net + tax

	result = sorted(grouped.values(), key=lambda r: r["total_amount"], reverse=True)
	return result


def fetch_item_rows(filters):
	doc_type = filters.doc_type
	child_table = f"{doc_type} Item"
	tree_cfg = TREE_TYPE_CONFIG[filters.tree_type]

	conditions = ["doc.docstatus = 1", "doc.company = %(company)s"]
	params = {
		"company": filters.company,
		"from_date": filters.from_date,
		"to_date": filters.to_date,
		"from_time": filters.get("from_time") or "00:00:00",
		"to_time": filters.get("to_time") or "23:59:59",
	}

	if doc_type == "Sales Order":
		conditions.append("doc.transaction_date BETWEEN %(from_date)s AND %(to_date)s")
	else:
		conditions.append(
			"TIMESTAMP(doc.posting_date, doc.posting_time) >= TIMESTAMP(%(from_date)s, %(from_time)s)"
		)
		conditions.append(
			"TIMESTAMP(doc.posting_date, doc.posting_time) <= TIMESTAMP(%(to_date)s, %(to_time)s)"
		)

	if doc_type == "Sales Invoice" and filters.get("pos_profile"):
		conditions.append("doc.pos_profile = %(pos_profile)s")
		params["pos_profile"] = filters.pos_profile

	if filters.get("item"):
		conditions.append("item_row.item_code = %(item)s")
		params["item"] = filters.item

	if filters.get("entity"):
		conditions.append(f"{tree_cfg['filter_expr']} = %(entity)s")
		params["entity"] = filters.entity

	where_clause = " AND ".join(conditions)

	return frappe.db.sql(
		f"""
		SELECT
			item_row.name AS row_name,
			item_row.parent AS parent,
			item_row.item_code AS item_code,
			item_row.qty AS qty,
			item_row.base_net_amount AS base_net_amount,
			doc.base_net_total AS doc_base_net_total,
			doc.base_total_taxes_and_charges AS doc_base_total_taxes,
			{tree_cfg['key_expr']} AS group_key,
			{tree_cfg['name_expr']} AS group_name
		FROM `tab{child_table}` item_row
		INNER JOIN `tab{doc_type}` doc
			ON doc.name = item_row.parent
		WHERE {where_clause}
		""",
		params,
		as_dict=True,
	)


def fetch_tax_details(doc_type, doc_names):
	"""Fetch item_wise_tax_detail JSON rows from Sales Taxes and Charges for the matched documents."""
	if not doc_names:
		return {}

	tax_rows = frappe.get_all(
		"Sales Taxes and Charges",
		filters={
			"parenttype": doc_type,
			"parent": ["in", doc_names],
		},
		fields=["parent", "item_wise_tax_detail", "base_tax_amount_after_discount_amount", "base_tax_amount"],
	)

	by_doc = defaultdict(lambda: defaultdict(float))
	for tax_row in tax_rows:
		detail_raw = tax_row.get("item_wise_tax_detail")
		if not detail_raw:
			continue
		try:
			detail = json.loads(detail_raw) if isinstance(detail_raw, str) else detail_raw
		except (TypeError, ValueError):
			continue
		if not isinstance(detail, dict):
			continue

		for key, val in detail.items():
			if isinstance(val, (list, tuple)) and len(val) >= 2:
				by_doc[tax_row["parent"]][key] += flt(val[1])

	return by_doc


def allocate_item_taxes(rows, tax_details_by_doc):
	"""Allocate each document's tax to its item rows using item_wise_tax_detail or proportional fallback."""
	rows_by_doc = defaultdict(list)
	for row in rows:
		rows_by_doc[row["parent"]].append(row)

	for doc_name, doc_rows in rows_by_doc.items():
		detail = tax_details_by_doc.get(doc_name)

		if detail:
			# Check if detail keys match row_name (newer ERPNext) or item_code (classic ERPNext)
			row_names = {r["row_name"] for r in doc_rows}
			if any(rn in detail for rn in row_names):
				for r in doc_rows:
					r["allocated_tax"] = flt(detail.get(r["row_name"], 0.0))
				continue

			# Keyed by item_code: distribute per item_code across matching rows in this document
			by_item = defaultdict(list)
			for r in doc_rows:
				by_item[r["item_code"]].append(r)

			matched_any = False
			for item_code, item_rows in by_item.items():
				if item_code in detail:
					matched_any = True
					item_tax = flt(detail[item_code])
					_distribute_amount(item_rows, item_tax)
				else:
					for r in item_rows:
						r["allocated_tax"] = 0.0

			if matched_any:
				continue

		# Fallback: allocate document's total taxes proportionally by net amount
		doc_total_tax = flt(doc_rows[0].get("doc_base_total_taxes"))
		doc_net_total = flt(doc_rows[0].get("doc_base_net_total"))
		if doc_total_tax and doc_net_total:
			for r in doc_rows:
				ratio = abs(flt(r["base_net_amount"])) / abs(doc_net_total)
				r["allocated_tax"] = doc_total_tax * ratio
		else:
			_distribute_amount(doc_rows, doc_total_tax)


def _distribute_amount(rows, total_amount):
	total_abs_net = sum(abs(flt(r["base_net_amount"])) for r in rows)
	if total_abs_net:
		for r in rows:
			r["allocated_tax"] = total_amount * (abs(flt(r["base_net_amount"])) / total_abs_net)
	else:
		share = total_amount / len(rows) if rows else 0.0
		for r in rows:
			r["allocated_tax"] = share
