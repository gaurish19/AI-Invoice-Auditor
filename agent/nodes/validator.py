import datetime

from dateutil import parser as dateutil_parser

from services import erp_client

from config import load_rules

from logging_setup import get_logger

from state import State


 

logger = get_logger(__name__)


 

_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y")


 

def _validate_and_normalize_date(fields: dict, missing_fields: list) -> None:

    date_str = fields.get("invoice_date")

    if not date_str:

        return


 

    for fmt in _DATE_FORMATS:

        try:

            fields["invoice_date"] = datetime.datetime.strptime(date_str, fmt).date().isoformat()

            return


 

        except ValueError:

            continue


 

    try:

        fields["invoice_date"] = dateutil_parser.parse(date_str, dayfirst=True).date().isoformat()

        return

    except (ValueError, OverflowError):

        pass



 

    fields["invoice_date"] = None

    if "invoice_date" not in missing_fields:

        missing_fields.append("invoice_date")


 

def data_validation_node(state: State) -> dict:

    rules = load_rules()

    fields = state.get("extracted_fields") or {}

    line_items = state.get("line_items") or []


 

    header_required = rules.get("required_fields", {}).get("header", [])

    line_required = rules.get("required_fields", {}).get("line_item", [])

    missing_fields = [f for f in header_required if not fields.get(f)]

    for item_index, item in enumerate(line_items, start=1):

        for field_name in line_required:

            if _line_item_value(item, field_name) is None:

                missing_fields.append(f"line_item_{item_index}.{field_name}")


 

    discrepancies = list(state.get("discrepancies") or [])

    _validate_and_normalize_date(fields, missing_fields)


 

    total_amount = fields.get("total_amount")

    tax_amount = fields.get("tax_amount")


 

    # start: total_amount_arithmetic previously ran unconditionally, assuming

    # total_amount == line_sum even when tax_amount is present -- which flags

    # every taxed invoice (total = subtotal + tax) as a false positive. Now it

    # only applies when there's genuinely no tax_amount extracted. But a missing

    # tax_amount doesn't mean the invoice is untaxed -- the extractor may have

    # simply failed to pick it out of the text. erp.sku_master.gst_rate is

    # seeded at a flat 10% for every SKU, so before flagging we also check

    # whether line_sum plus that standard 10% GST matches total_amount; only

    # flag if the total matches neither the untaxed nor the taxed expectation.

    if total_amount and line_items and tax_amount is None:

        line_sum = sum(item["line_total"] for item in line_items)

        deviation = abs(line_sum - total_amount) / total_amount

        tax_inclusive_deviation = abs(line_sum * 1.10 - total_amount) / total_amount

        total_tolerance = _tolerance_fraction(rules, "tax_difference_percent")

        if deviation > total_tolerance and tax_inclusive_deviation > total_tolerance:

            mismatch_action = rules.get("validation_policies", {}).get("total_mismatch_action", "manual_review")

            discrepancies.append(

                {

                    "field_name": "total_amount_arithmetic",

                    "invoice_value": str(total_amount),

                    "erp_value": str(line_sum),

                    "deviation_pct": round(deviation, 4),

                    "severity": _policy_severity(mismatch_action),

                }

            )

    # end


 

    if tax_amount is not None and total_amount and line_items:

        line_sum = sum(item["line_total"] for item in line_items)

        expected_total = line_sum + tax_amount

        tax_deviation = abs(expected_total - total_amount) / total_amount


 

        if tax_deviation > _tolerance_fraction(rules, "tax_difference_percent"):

            discrepancies.append(

                {

                    "field_name": "tax_calculation",

                    "invoice_value": str(total_amount),

                    "erp_value": str(expected_total),

                    "deviation_pct": round(tax_deviation, 4),

                    "severity": _policy_severity(rules.get("validation_policies", {}).get("total_mismatch_action", "manual_review")),

                }

            )


 

    logger.info("Data validation: %d missing field(s), %d discrepancy(ies)", len(missing_fields), len(discrepancies))

    return {"missing_fields": missing_fields, "discrepancies": discrepancies, "extracted_fields": fields}


 

def _pct_diff(invoice_value: float, erp_value: float) -> float:

    if erp_value == 0:

        return 0.0 if invoice_value == 0 else 1.0


 

    return abs(invoice_value - erp_value) / abs(erp_value)


 

def business_validation_node(state: State) -> dict:

    rules = load_rules()

    fields = state.get("extracted_fields") or {}

    line_items = state.get("line_items") or []

    discrepancies = list(state.get("discrepancies") or [])


 

    po_number = fields.get("po_number")

    po = erp_client.get_purchase_order(po_number) if po_number else None



 

    _CURRENCY_ACTION_SEVERITY = {"reject": "high", "manual_review": "medium", "flag": "low"}


 

    invoice_currency = fields.get("currency")

    if invoice_currency and invoice_currency not in rules["accepted_currencies"]:

        action = rules["validation_policies"]["invalid_currency_action"]

        discrepancies.append(

            {

                "field_name": "currency_not_accepted",

                "invoice_value": invoice_currency,

                "erp_value": ", ".join(rules["accepted_currencies"]),

                "deviation_pct": None,

                "severity": _CURRENCY_ACTION_SEVERITY.get(action, "medium"),

            }

        )


 

    if po is None:

        discrepancies.append(

            {

                "field_name": "po_number",

                "invoice_value": po_number,

                "erp_value": None,

                "deviation_pct": None,

                "severity": "high",

            }

        )

        return {"discrepancies": discrepancies}


 

    vendor = erp_client.get_vendor(po["vendor_id"])

    invoice_vendor = (fields.get("vendor_name") or "").strip().lower()


 

    if vendor and invoice_vendor and invoice_vendor != vendor["vendor_name"].strip().lower():

        discrepancies.append(

            {

                "field_name": "vendor_name",

                "invoice_value": fields.get("vendor_name"),

                "erp_value": vendor["vendor_name"],

                "deviation_pct": None,

                "severity": "high",

            }

        )


 

    invoice_currency = fields.get("currency")


 

    if invoice_currency and invoice_currency != po["currency"]:

        discrepancies.append(

            {

                "field_name": "currency",

                "invoice_value": invoice_currency,

                "erp_value": po["currency"],

                "deviation_pct": None,

                "severity": "medium",

            }

        )


 

    po_lines_by_sku = {li["sku_code"]: li for li in po["line_items"]}

    price_tolerance = _tolerance_fraction(rules, "price_difference_percent")

    quantity_tolerance = _tolerance_fraction(rules, "quantity_difference_percent")

    for item in line_items:

        sku_code = item.get("item_code")

        po_line = po_lines_by_sku.get(sku_code)

        if po_line is None:

            sku = erp_client.get_sku(sku_code)

            discrepancies.append({

                "field_name": f"unknown_sku:{sku_code}" if sku is None else f"sku_not_on_po:{sku_code}",

                "invoice_value": sku_code,

                "erp_value": None,

                "deviation_pct": None,

                "severity": "high" if sku is None else "medium",

            })

            continue


 

        invoice_qty = float(item.get("quantity", 0))

        po_qty = float(po_line["quantity"])

        qty_dev = _pct_diff(invoice_qty, po_qty)

        if qty_dev > quantity_tolerance:

            discrepancies.append({

                "field_name": f"quantity:{sku_code}",

                "invoice_value": str(invoice_qty),

                "erp_value": str(po_qty),

                "deviation_pct": round(qty_dev, 4),

                "severity": "medium",

            })


 

        invoice_price = float(item.get("unit_price", 0))

        po_price = float(po_line["unit_price"])

        price_dev = _pct_diff(invoice_price, po_price)

        if price_dev > price_tolerance:

            discrepancies.append({

                "field_name": f"unit_price:{sku_code}",

                "invoice_value": str(invoice_price),

                "erp_value": str(po_price),

                "deviation_pct": round(price_dev, 4),

                "severity": "medium",

            })


 

    tax_amount = fields.get("tax_amount")

    if tax_amount is not None and line_items:

        expected_tax = 0.0

        all_rates_known = True

        for item in line_items:

            sku = erp_client.get_sku(item.get("item_code"))

            if sku is None or sku.get("gst_rate") is None:

                all_rates_known = False

                break

            expected_tax += float(item.get("line_total", 0)) * (float(sku["gst_rate"]) / 100.0)


 

        if all_rates_known:

            tax_dev = _pct_diff(float(tax_amount), expected_tax)

            if tax_dev > _tolerance_fraction(rules, "tax_difference_percent"):

                discrepancies.append({

                    "field_name": "tax_calculation_erp",

                    "invoice_value": str(tax_amount),

                    "erp_value": str(round(expected_tax, 2)),

                    "deviation_pct": round(tax_dev, 4),

                    "severity": "medium",

                })

            else:

                discrepancies[:] = [d for d in discrepancies if d.get("field_name") != "tax_calculation"]


 

    logger.info("Business validation: %d discrepancy(ies)", len(discrepancies))

    return {"discrepancies": discrepancies}


def _line_item_value(item: dict, field_name: str):

    aliases = {"qty": "quantity", "total": "line_total"}

    return item.get(aliases.get(field_name, field_name))



def _tolerance_fraction(rules: dict, rule_name: str) -> float:

    return float(rules.get("tolerances", {}).get(rule_name, 0)) / 100.0



def _policy_severity(action: str) -> str:

    return {"reject": "high", "manual_review": "medium", "flag": "low"}.get(action, "medium")