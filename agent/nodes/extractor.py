import pdfplumber

import pytesseract

from docx import Document

from pdf2image import convert_from_path

from PIL import Image


 

from config import load_rules

from logging_setup import get_logger

from state import State


 

logger = get_logger(__name__)



 

import json


 

from llm import llm

from services import cache



 

STRUCTURE_PROMPT_HEADER = """Extract structured fields from the invoice text below. Return ONLY valid JSON

(no markdown fences, no commentary) matching exactly this shape:


 

{

  "invoice_number": <string or null>,

  "po_number": <string or null>,

  "vendor_name": <string or null>,

  "invoice_date": <string or null>,

  "currency": <3-letter ISO code string or null>,

  "total_amount": <number or null>,

  "tax_amount": <number or null>,

  "tax_rate": <number or null>,

  "line_items": [

    {"item_code": <string>, "description": <string>, "quantity": <number>, "unit_price": <number>, "line_total": <number>}

  ]

}


 

Only use values explicitly present in the text below. Never invent a value: use null

(or omit an item from line_items) when it is not present. Do not reformat invoice_date;

return it exactly as written in the text. tax_amount is the currency value of the tax

(e.g. "147.00"); tax_rate is the percentage (e.g. a line reading "Tax (10%): 147.00"

means tax_rate=10 and tax_amount=147.00) -- never put the percentage number into

tax_amount or the currency amount into tax_rate.


 

Text:

"""




 

def extract_pdf_text(file_path: str) -> tuple[str, str]:

   text_parts = []

   with pdfplumber.open(file_path) as pdf:

       for page in pdf.pages:

           page_text = page.extract_text()

           if page_text:

               text_parts.append(page_text)

   text = "\n".join(text_parts)

   if text.strip():

       return text, "pdf_text"


 

   # No embedded text layer: fall back to OCR over rendered page images.

   images = convert_from_path(file_path)

   ocr_text = "\n".join(pytesseract.image_to_string(img, lang="eng+spa+deu") for img in images)

   return ocr_text, "ocr"



 

def extract_docx_text(file_path: str) -> tuple[str, str]:

   doc = Document(file_path)

   return "\n".join(p.text for p in doc.paragraphs), "docx_text"



 

def extract_image_text(file_path: str) -> tuple[str, str]:

   image = Image.open(file_path)

   return pytesseract.image_to_string(image, lang="eng+spa+deu"), "ocr"



 

def extract_node(state: State) -> dict:

   file_path = state["file_path"]

   lower = file_path.lower()

   if lower.endswith(".pdf"):

       text, method = extract_pdf_text(file_path)

   elif lower.endswith(".docx"):

       text, method = extract_docx_text(file_path)

   elif lower.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif")):

       text, method = extract_image_text(file_path)

   else:

       raise ValueError(f"Unsupported file type: {file_path}")

   logger.info("Extracted %d chars from %s via %s", len(text), file_path, method)

   return {"raw_extracted_text": text, "extraction_method": method}



 

def _parse_llm_json(content: str) -> dict:

   cleaned = content.strip()

   if cleaned.startswith("```"):

       cleaned = cleaned.strip("`")

       cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned

   return json.loads(cleaned)



 

def _extract_fields_and_items(text: str) -> tuple[dict, list[dict]]:

   prompt = STRUCTURE_PROMPT_HEADER + text

   content = cache.cached_llm_invoke(llm, prompt)

   data = _parse_llm_json(content)


 

   raw_items = data.pop("line_items", None) or []

   fields = {k: v for k, v in data.items() if v is not None}


 

   if "total_amount" in fields:

       fields["total_amount"] = float(fields["total_amount"])

   if "tax_amount" in fields:

       fields["tax_amount"] = float(fields["tax_amount"])

   if "tax_rate" in fields:

       fields["tax_rate"] = float(fields["tax_rate"])


 

   # No 3-letter ISO code returned: fall back to a currency symbol scan.

   if "currency" not in fields:

       symbol_map = load_rules().get("currency_symbol_map", {})

       for symbol, iso_code in symbol_map.items():

           if symbol in text:

               fields["currency"] = iso_code

               break


 

   line_items = [

       {

           "item_code": item.get("item_code"),

           "description": item.get("description"),

           "quantity": float(item["quantity"]),

           "unit_price": float(item["unit_price"]),

           "line_total": float(item["line_total"]),

       }

       for item in raw_items

       if item.get("quantity") is not None

       and item.get("unit_price") is not None

       and item.get("line_total") is not None

   ]


 

   return fields, line_items



 

def parse_fields_node(state: State) -> dict:

   text = state.get("translated_text") or state["raw_extracted_text"] or ""

   fields, line_items = _extract_fields_and_items(text)

   logger.info("Parsed %d field(s), %d line item(s)", len(fields), len(line_items))

   return {"extracted_fields": fields, "line_items": line_items}


 