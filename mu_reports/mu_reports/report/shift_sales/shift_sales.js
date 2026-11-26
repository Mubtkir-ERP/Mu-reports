// Copyright (c) 2026, Mu Reports and contributors
// For license information, please see license.txt

frappe.query_reports["Shift Sales"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "period_preset",
			label: __("Period"),
			fieldtype: "Select",
			options: [
				{ label: "", value: "" },
				{ label: __("Daily"), value: "Daily" },
				{ label: __("Weekly"), value: "Weekly" },
			],
			default: "Daily",
			on_change: function () {
				const preset = frappe.query_report.get_filter_value("period_preset");
				const today = frappe.datetime.get_today();
				if (preset === "Daily") {
					frappe.query_report.set_filter_value("from_date", today);
					frappe.query_report.set_filter_value("to_date", today);
				} else if (preset === "Weekly") {
					const start = frappe.datetime.week_start
						? frappe.datetime.week_start()
						: frappe.datetime.add_days(today, -6);
					const end = frappe.datetime.week_end
						? frappe.datetime.week_end()
						: today;
					frappe.query_report.set_filter_value("from_date", start);
					frappe.query_report.set_filter_value("to_date", end);
				}
			},
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "from_time",
			label: __("From Time"),
			fieldtype: "Time",
			default: "00:00:00",
		},
		{
			fieldname: "to_time",
			label: __("To Time"),
			fieldtype: "Time",
			default: "23:59:59",
		},
		{
			fieldname: "pos_profile",
			label: __("POS Profile"),
			fieldtype: "Link",
			options: "POS Profile",
			get_query: function () {
				const company = frappe.query_report.get_filter_value("company");
				if (company) {
					return { filters: { company: company } };
				}
			},
		},
		{
			fieldname: "doc_type",
			label: __("Order Type"),
			fieldtype: "Select",
			options: [
				{ label: __("Sales Invoice"), value: "Sales Invoice" },
				{ label: __("Sales Order"), value: "Sales Order" },
				{ label: __("Delivery Note"), value: "Delivery Note" },
			],
			default: "Sales Invoice",
			reqd: 1,
		},
		{
			fieldname: "tree_type",
			label: __("Type"),
			fieldtype: "Select",
			options: [
				{ label: __("Item"), value: "Item" },
				{ label: __("Item Group"), value: "Item Group" },
				{ label: __("Customer"), value: "Customer" },
				{ label: __("Customer Group"), value: "Customer Group" },
				{ label: __("Cost Center"), value: "Cost Center" },
				{ label: __("Project"), value: "Project" },
				{ label: __("Territory"), value: "Territory" },
			],
			default: "Item",
			reqd: 1,
			on_change: function () {
				frappe.query_report.set_filter_value("entity", "");
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "entity",
			label: __("Select Entity"),
			fieldtype: "Dynamic Link",
			options: "tree_type",
		},
		{
			fieldname: "item",
			label: __("Select Item"),
			fieldtype: "Link",
			options: "Item",
		},
	],
};
