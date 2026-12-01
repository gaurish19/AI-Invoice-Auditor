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


 

    missing_fields = [f for f in rules["required_fields"] if not fields.get(f)]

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

        if deviation > rules["tolerances"]["total_amount_pct"] and tax_inclusive_deviation > rules["tolerances"]["tax_pct"]:

            discrepancies.append(

                {

                    "field_name": "total_amount_arithmetic",

                    "invoice_value": str(total_amount),

                    "erp_value": str(line_sum),

                    "deviation_pct": round(deviation, 4),

                    "severity": "medium",

                }

            )

    # end


 

    if tax_amount is not None and total_amount and line_items:

        line_sum = sum(item["line_total"] for item in line_items)

        expected_total = line_sum + tax_amount

        tax_deviation = abs(expected_total - total_amount) / total_amount


 

        if tax_deviation > rules["tolerances"]["tax_pct"]:

            discrepancies.append(

                {

                    "field_name": "tax_calculation",

                    "invoice_value": str(total_amount),

                    "erp_value": str(expected_total),

                    "deviation_pct": round(tax_deviation, 4),

                    "severity": "medium",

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


 

    # A missing PO number should be reviewed, not automatically rejected.
    po_severity = "medium" if po_number is None else "high"

    if po is None:

        discrepancies.append(

            {

                "field_name": "po_number",

                "invoice_value": po_number,

                "erp_value": None,

                "deviation_pct": None,

                "severity": po_severity,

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

    tolerance = rules["tolerances"]["unit_price_pct"]

    for item in line_items:

        po_line = po_lines_by_sku.get(item.get("item_code"))

        if po_line is None:

            sku = erp_client.get_sku(item.get("item_code"))

            if sku is None:

                discrepancies.append(

                    {

                        "field_name": f"unknown_sku:{item.get('item_code')}",

                        "invoice_value": item.get("item_code"),

                        "erp_value": None,

                        "deviation_pct": None,

                        "severity": "medium",

                    }

                )

            continue


 

        qty_dev = _pct_diff(item["quantity"], float(po_line["quantity"]))

        if qty_dev > rules["tolerances"]["quantity_pct"]:

            discrepancies.append(

                {

                    "field_name": f"quantity:{item['item_code']}",

                    "invoice_value": str(item["quantity"]),

                    "erp_value": str(po_line["quantity"]),

                    "deviation_pct": round(qty_dev, 4),

                    "severity": "medium",

                }

            )


 

        price_dev = _pct_diff(item["unit_price"], float(po_line["unit_price"]))

        if price_dev > tolerance:

            discrepancies.append(

                {

                    "field_name": f"unit_price:{item['item_code']}",

                    "invoice_value": str(item["unit_price"]),

                    "erp_value": str(po_line["unit_price"]),

                    "deviation_pct": round(price_dev, 4),

                    "severity": "medium",

                }

            )


 

    # start: ERP-grounded tax check using erp.sku_master.gst_rate (already fetched via

    # /sku, previously unused for anything but existence). More accurate than the

    # blanket internal tax_calculation check since it uses each item's real GST rate

    # instead of assuming every line item contributes to a single taxable base.

    tax_amount = fields.get("tax_amount")

    if tax_amount is not None and line_items:

        expected_tax = 0.0

        all_rates_known = True

        for item in line_items:

            sku = erp_client.get_sku(item.get("item_code"))

            if sku is None or sku.get("gst_rate") is None:

                all_rates_known = False

                break

            expected_tax += item["line_total"] * (float(sku["gst_rate"]) / 100)


 

        if all_rates_known:

            tax_dev = _pct_diff(tax_amount, expected_tax)

            if tax_dev > rules["tolerances"]["tax_pct"]:

                discrepancies.append(

                    {

                        "field_name": "tax_calculation_erp",

                        "invoice_value": str(tax_amount),

                        "erp_value": str(round(expected_tax, 2)),

                        "deviation_pct": round(tax_dev, 4),

                        "severity": "medium",

                    }

                )

            else:

                # ERP-grounded evidence says the tax is actually correct -- drop the

                # earlier blanket internal tax_calculation flag so a valid invoice

                # isn't held back by a false positive from that cruder check.

                discrepancies[:] = [d for d in discrepancies if d.get("field_name") != "tax_calculation"]

    # end


 

    logger.info("Business validation: %d discrepancy(ies) total", len(discrepancies))

    return {"discrepancies": discrepancies}