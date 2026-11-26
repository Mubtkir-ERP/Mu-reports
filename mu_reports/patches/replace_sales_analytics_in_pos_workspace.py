import json

import frappe

POS_WORKSPACE_CANDIDATES = ("POS", "Point of Sale", "Retail", "نقاط البيع")
OLD_REPORT = "Sales Analytics"
NEW_REPORT = "Shift Sales"


def _is_pos_workspace(ws_meta):
	for field in ("name", "title", "label"):
		val = (ws_meta.get(field) or "").strip()
		if not val:
			continue
		if val in POS_WORKSPACE_CANDIDATES:
			return True
		lower = val.lower()
		if "pos" in lower.split() or "point of sale" in lower or "نقاط البيع" in val:
			return True
	return False


def _update_workspace_content(content_str, old_labels, new_label):
	if not content_str:
		return json.dumps(
			[
				{
					"id": frappe.generate_hash(length=10),
					"type": "shortcut",
					"data": {"shortcut_name": new_label, "col": 3},
				}
			]
		)

	try:
		blocks = json.loads(content_str)
	except (TypeError, ValueError):
		return content_str

	if not isinstance(blocks, list):
		return content_str

	updated = False
	has_new = False
	last_shortcut_idx = -1

	for idx, block in enumerate(blocks):
		if not isinstance(block, dict) or block.get("type") != "shortcut":
			continue
		last_shortcut_idx = idx
		data = block.get("data") or {}
		sname = data.get("shortcut_name")
		if sname == new_label:
			has_new = True
		elif sname in old_labels:
			data["shortcut_name"] = new_label
			block["data"] = data
			updated = True
			has_new = True

	if not has_new:
		new_block = {
			"id": frappe.generate_hash(length=10),
			"type": "shortcut",
			"data": {"shortcut_name": new_label, "col": 3},
		}
		if last_shortcut_idx >= 0:
			blocks.insert(last_shortcut_idx + 1, new_block)
		else:
			blocks.append(new_block)
		updated = True

	return json.dumps(blocks) if updated else content_str


def execute():
	if not frappe.db.exists("Report", NEW_REPORT):
		return

	workspaces = frappe.get_all(
		"Workspace",
		fields=["name", "title", "label"],
	)

	target_names = [ws["name"] for ws in workspaces if _is_pos_workspace(ws)]
	if not target_names:
		return

	for ws_name in target_names:
		ws = frappe.get_doc("Workspace", ws_name)
		old_labels = {OLD_REPORT, "تحليل المبيعات"}
		replaced = False
		already_has_new = False

		for row in ws.get("shortcuts") or []:
			if row.type == "Report" and row.link_to == NEW_REPORT:
				already_has_new = True
			elif row.type == "Report" and row.link_to == OLD_REPORT:
				if row.label:
					old_labels.add(row.label)
				row.link_to = NEW_REPORT
				row.label = NEW_REPORT
				if hasattr(row, "report_ref_doctype"):
					row.report_ref_doctype = "Sales Invoice"
				replaced = True

		if not replaced and not already_has_new:
			ws.append(
				"shortcuts",
				{
					"type": "Report",
					"link_to": NEW_REPORT,
					"label": NEW_REPORT,
					"report_ref_doctype": "Sales Invoice",
				},
			)

		ws.content = _update_workspace_content(ws.content, old_labels, NEW_REPORT)
		ws.flags.ignore_links = True
		ws.save(ignore_permissions=True)
