"""Read supported text statements in memory. Fail closed on unclear transaction rows."""
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from decimal import Decimal
from io import BytesIO

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException


class StatementError(ValueError):
    """A statement error safe to display without exposing the uploaded text."""


_PASSWORD = "الكشف محمي بكلمة مرور. اختر نسخة غير محمية أو ملف Excel أو CSV."
_LAYOUT = "لم نتعرف على جدول العمليات في هذا الكشف. اختر ملف Excel أو CSV يحتوي على التاريخ والمبلغ."
_UNCLEAR = "تعذّرت قراءة تاريخ أو مبلغ بعض العمليات بثقة. استخدم كشفًا أوضح أو ملف Excel أو CSV."
_MISMATCH = "مبالغ العمليات لا تطابق الرصيد أو إجماليات الكشف. اختر نسخة أوضح أو ملف Excel أو CSV."
_LIMIT = "الكشف طويل. اختر فترة أقصر لا تتجاوز 50 صفحة و1000 عملية."
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬−", "01234567890123456789.,-")
_DATE = re.compile(r"(?<!\d)(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})(?!\d)")
_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_MONEY = re.compile(rf"(?:[+\-]?{_NUM}|\({_NUM}\)|{_NUM}-)")
_SAR_ROW = re.compile(rf"(?<!\S)({_NUM})\s*SAR\s+({_NUM})\s*SAR\s+(-?{_NUM})\s*SAR(?!\S)", re.I)


def _text(s):
    s = unicodedata.normalize("NFKC", s).translate(_DIGITS)
    return re.sub(r"[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeffـً-ْ]", "", s).strip()


def _label(s):
    # Do not pass bank references, account numbers or payment cards into expense titles.
    s = re.sub(r"(?i)(?:\b(?:account|iban|acct|a/c)\b|رقم الحساب|آيبان)\s*(?:no\.?|number|رقم)?\s*[:#-]?\s*[\w*-]*\d[\w*-]*", "", s)
    s = re.sub(r"(?i)\bSA(?:[- ]*\d){22}\b|(?:\d[ -]?){7,}", "", s)
    return " ".join(s.split())[:120]


def _money(s):
    s = re.sub(r"(?i)SAR|SR|ر\.?س\.?|ريال", "", s).strip()
    if s in ("", "-", "—", "–"):
        return ""
    s = re.sub(r"^([+-])\s+", r"\1", s)
    if len(s) > 25 or not _MONEY.fullmatch(s):
        raise StatementError(_UNCLEAR)
    s = s.replace(",", "")
    return "-" + s.strip("()-") if s.endswith((")", "-")) else s


def _sar_summary(lines):
    """Identify the stacked SAR layout only when all six control figures are present."""
    labels = ("Opening Balance", "Closing Balance", "Number Of Deposits",
              "Number Of Withdrawals", "Total Deposits", "Total Withdrawals")
    text = "\n".join(lines)
    values = []
    for n, label in enumerate(labels):
        pattern = r"(\d+)" if n in (2, 3) else rf"(-?{_NUM})\s*SAR"
        match = re.search(rf"\b{label}\s*:?\s*{pattern}(?=\s|$)", text, re.I)
        if not match:
            return None
        values.append(Decimal(_money(match[1])))
    return values


def _sar_rows(lines, summary):
    """Read a date/time followed by a debit, credit and running balance in SAR."""
    current, closing, nc, nd, credit, debit = summary
    rows = [["Date", "Description", "Debit", "Credit", "Balance"]]
    pending = None
    for i, line in enumerate(lines):
        date = re.match(r"(\d{4}/\d{2}/\d{2})\s+Time\s*:\s*\d{2}:\d{2}", line, re.I)
        if date:
            if pending:
                raise StatementError(_UNCLEAR)
            pending = date[1]
            title = lines[i-1] if i else ""
            title = "" if re.search(r"\d|IBAN|Account|Customer|Balance", title, re.I) else _label(title)
            start = i
        match = _SAR_ROW.search(line)
        if not match:
            continue
        if not pending or i - start > 4 or len(_SAR_ROW.findall(line)) != 1:
            raise StatementError(_UNCLEAR)
        raw = [_money(v) for v in match.groups()]
        d, c, balance = map(Decimal, raw)
        if bool(d) == bool(c) or current + c - d != balance:
            raise StatementError(_MISMATCH)
        rows.append([pending, title, *raw])
        pending = None
        current = balance
        credit -= c
        debit -= d
        nc -= bool(c)
        nd -= bool(d)
    if pending or current != closing or any((nc, nd, credit, debit)):
        raise StatementError(_MISMATCH)
    return rows


_HEADERS = {
    "Date": "date|التاريخ|تاريخ",
    "Debit": "debit|debits|withdrawals?|dr|المدين|مدين|سحب|المسحوبات|مسحوبات|السحب|الخصم|خصم",
    "Credit": "credit|credits|deposits?|cr|الدائن|دائن|الايداعات|الإيداعات|إيداع|ايداع|إيداعات|ايداعات",
    "Balance": "balance|الرصيد|رصيد",
    "Amount": "amount|value|مبلغ|المبلغ|القيمة",
    "Type": "type|نوع|النوع",
    "Description": "description|details?|narration|particulars|البيان|بيان|الوصف|وصف|التفاصيل|تفاصيل",
}
_KEYS = {key: re.compile(rf"\b(?:{expr})\b", re.I) for key, expr in _HEADERS.items()}


def _lines(page):
    # Large diagonal watermarks can cross the digits in several independent rows.
    if len(page.chars) > 30_000 or len(page.edges) > 8_000:
        raise StatementError(_LIMIT)
    page = page.filter(lambda o: o["object_type"] != "char" or
                       (o["upright"] and abs(o["matrix"][1]) < .01))
    words = page.extract_words(x_tolerance=1.5, y_tolerance=3)
    lines = []
    for word in sorted(words, key=lambda w: w["top"] + w["bottom"]):
        value = _text(word["text"])
        if not value:
            continue
        y = (word["top"] + word["bottom"]) / 2
        if not lines or y - lines[-1][0] > max(3, word["height"] * .55):
            lines.append((y, []))
        lines[-1][1].append((word["x0"], word["x1"], value))
    return [(y, sorted(words)) for y, words in lines]


def _header(y, words, edges):
    raw = " ".join(w[2] for w in words)
    reverse = not _KEYS["Date"].search(raw) and bool(_KEYS["Date"].search(raw[::-1]))
    if not _KEYS["Date"].search(raw) and not reverse:
        return None
    bars = Counter(round(e["x0"]) for e in edges if e["top"] <= y <= e["bottom"])
    groups = []
    for left, right, text in words:
        if groups and left - groups[-1][1] <= 5 and not any(groups[-1][1] < x < left for x in bars):
            groups[-1][1] = right
            groups[-1][2] += " " + text
        else:
            groups.append([left, right, text])
    keys, cuts = [], []
    for i, (left, right, text) in enumerate(groups):
        if i:
            end = groups[i-1][1]
            center = (end + left) / 2
            cuts.append(min((x for x in bars if end < x < left), key=lambda x: (-bars[x], abs(x-center)), default=center))
        matches = [k for k, rx in _KEYS.items() if rx.search(text) or rx.search(text[::-1])]
        # One shared Dr/Cr heading does not identify a withdrawal column.
        keys.append("Type" if {"Debit", "Credit"}.issubset(matches) else next(iter(matches), ""))
    if "Date" not in keys or not {"Amount", "Debit"}.intersection(keys):
        return None
    if any(keys.count(k) > 1 for k in keys if k) or ("Amount" in keys and {"Debit", "Credit"}.intersection(keys)):
        raise StatementError(_LAYOUT)
    return keys, cuts, reverse


def _cells(words, header):
    keys, cuts, reverse = header
    cells = {k: [] for k in keys if k}
    for left, right, value in words:
        key = keys[bisect_right(cuts, (left + right) / 2)]
        if key:
            cells[key].append(value)
    row = {k: " ".join(v) for k, v in cells.items()}
    if reverse:
        for key in ("Description", "Type"):
            if key in row:
                row[key] = re.sub(r"[\u0600-\u06ff ]+", lambda m: m[0][::-1], row[key]).strip()
    return row


def _finish(row, previous):
    for key in ("Amount", "Debit", "Credit", "Balance"):
        if key in row:
            row[key] = _money(row[key])
    if "Amount" in row:
        if not row["Amount"] or not Decimal(row["Amount"]):
            raise StatementError(_UNCLEAR)
        if row.get("Balance") and previous.get("Balance"):
            change = abs(Decimal(row["Balance"]) - Decimal(previous["Balance"]))
            if change not in (abs(Decimal(row["Amount"])), abs(Decimal(previous["Amount"]))):
                raise StatementError(_MISMATCH)
    else:
        d = abs(Decimal(row["Debit"] or "0"))
        c = abs(Decimal(row.get("Credit") or "0"))
        if bool(d) == bool(c):
            raise StatementError(_UNCLEAR)
        row["_delta"] = c - d
        # Allow oldest-first and newest-first statements, checking adjacent balances.
        if row.get("Balance") and previous.get("Balance") and "_delta" in previous:
            delta = Decimal(row["Balance"]) - Decimal(previous["Balance"])
            directions = {1, -1}
            if delta != row["_delta"]:
                directions.discard(1)
            if delta != -previous["_delta"]:
                directions.discard(-1)
            row["_order"] = directions.intersection(previous.get("_order", directions))
            if not row["_order"]:
                raise StatementError(_MISMATCH)
    if "Description" in row:
        row["Description"] = _label(row["Description"])
    if "Type" in row:
        row["Type"] = _label(row["Type"])


def _table(pages):
    header = columns = None
    rows = []
    for number, (lines, edges) in enumerate(pages, 1):
        before = len(rows)
        pending = {}
        in_table = False
        for y, words in lines:
            layout = _header(y, words, edges)
            if layout:
                if pending or (header and set(header[0]) != set(layout[0])):
                    raise StatementError(_UNCLEAR)
                header = layout
                columns = [k for k in ("Date", "Description", "Debit", "Credit", "Amount", "Type", "Balance")
                           if k in header[0]]
                in_table = True
                continue
            raw = " ".join(w[2] for w in words)
            if not header:
                continue
            row = _cells(words, header)
            date = _DATE.search(row["Date"])
            if not in_table and not date:
                continue
            in_table = True
            if not date and re.search(r"(?i)^(?:page\s*\d|صفحة|الصفحة|customer care)\b", raw):
                continue
            amount = any(re.search(r"\d", row.get(k, "")) for k in ("Amount", "Debit", "Credit"))
            if not amount and re.search(r"(?i)\b(?:(?:opening|closing|beginning|ending) balance|الرصيد الافتتاحي|الرصيد الختامي|رصيد افتتاحي|رصيد سابق|الرصيد السابق)\b",
                         raw + " " + row.get("Description", "")):
                continue
            if date:
                if pending or len(_DATE.findall(row["Date"])) != 1:
                    raise StatementError(_UNCLEAR)
                row["Date"] = date[0]
                pending = row
            elif _DATE.search(raw):
                raise StatementError(_UNCLEAR)
            elif pending:
                for key, value in row.items():
                    if key != "Date" and value:
                        pending[key] = (pending[key] + " " + value).strip()
            elif amount or re.search(r"\d[.,]\d{2}\b", row.get("Balance", "")):
                raise StatementError(_UNCLEAR)
            if pending and amount:
                _finish(pending, rows[-1] if rows else {})
                rows.append(pending)
                pending = {}
        if pending:
            raise StatementError(_UNCLEAR)
        if len(rows) == before:
            raise StatementError(f"الصفحة {number}. {_LAYOUT}")
    return [columns] + [[row[k] for k in columns] for row in rows]


def extract_pdf(data: bytes) -> list[list[str]]:
    """Return text cells for the same manual preview and mapping used by CSV and Excel."""
    if len(data) > 2_000_000:
        raise StatementError("حجم الملف يتجاوز 2 ميجابايت.")
    if not data.lstrip().startswith(b"%PDF-"):
        raise StatementError("الملف ليس مستند PDF صالحًا.")
    try:
        with pdfplumber.open(BytesIO(data)) as doc:
            if doc.doc.encryption:
                raise StatementError(_PASSWORD)
            if len(doc.pages) > 50:
                raise StatementError(_LIMIT)
            pages = []
            characters = 0
            for page in doc.pages:
                characters += len(page.chars)
                if characters > 300_000:
                    raise StatementError(_LIMIT)
                lines = _lines(page)
                if not lines:
                    raise StatementError(f"لا يوجد نص مقروء في الصفحة {page.page_number}. اختر كشف PDF بنص قابل للتحديد أو ملف Excel أو CSV.")
                pages.append((lines, page.vertical_edges))
                page.close()
        if not pages:
            raise StatementError(_LAYOUT)
        text = [" ".join(w[2] for w in words) for lines, _ in pages for _, words in lines]
        summary = _sar_summary(text[:60])
        rows = _sar_rows(text, summary) if summary and any(_SAR_ROW.search(s) for s in text) else _table(pages)
        if len(rows) < 2:
            raise StatementError(_LAYOUT)
        if len(rows) > 1001:
            raise StatementError(_LIMIT)
        return rows
    except (PDFPasswordIncorrect, PdfminerException) as exc:
        if isinstance(exc, PDFPasswordIncorrect) or isinstance(exc.__context__, PDFPasswordIncorrect):
            raise StatementError(_PASSWORD) from None
        raise StatementError("ملف PDF تالف أو غير مدعوم. اختر نسخة سليمة من كشف الحساب.") from None
    except StatementError:
        raise
    except Exception:
        raise StatementError("تعذّر فتح كشف PDF. اختر نسخة سليمة غير محمية أو ملف Excel أو CSV.") from None
