"""Monthly budget, statement review and the participant's Arabic PDF."""
import csv
import re
from dataclasses import asdict, dataclass
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from zipfile import ZipFile

from awareness_report import new_document, GREEN, GOLD, TEXT, PALE, ROOT
from advice import packaged_menu
from seasonal_offers import riyadh_today

CATEGORIES = ("طعام", "نقل", "تسوق", "صحة", "تعليم", "ترفيه", "فواتير", "سكن", "أخرى")
MOODS = ("سعيد", "حزين", "متوتر", "ملل")
FIXED = {"rent": "السكن", "bills": "الفواتير", "debt": "الأقساط", "family": "المعالون", "school": "التعليم"}


def amount(value):
    """Store money in halalas. Reject extra precision instead of rounding inputs."""
    try:
        raw = str(value).strip().replace("٫", ".").replace("٬", "")
        number = Decimal(raw)
        if not number.is_finite() or not 0 <= number <= 999999999 or number != number.quantize(Decimal("0.01")):
            raise InvalidOperation
        return int(number * 100)
    except (InvalidOperation, ValueError):
        raise ValueError("أدخل مبلغا صحيحا بالريال بمنزلتين عشريتين كحد أقصى.") from None


def day(value):
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError("استخدم صيغة السنة والشهر واليوم مثل 2026-12-01.") from None


@dataclass(frozen=True)
class FinancialProfile:
    """Income and fixed obligations for a month, in halalas."""

    salary: int = 0
    rent: int = 0
    bills: int = 0
    debt: int = 0
    family: int = 0
    school: int = 0

    @classmethod
    def from_input(cls, fields):
        costs = {key: amount(fields.get(key) or 0) for key in FIXED}
        return cls(salary=amount(fields["salary"]), **costs)

    @property
    def commitments(self):
        return self.rent + self.bills + self.debt + self.family + self.school

    @property
    def available(self):
        return self.salary - self.commitments


@dataclass(frozen=True)
class Expense:
    """A validated transaction, shared by manual entry and statement import."""

    date: str
    category: str
    amount: int
    title: str
    mood: str | None = None

    @classmethod
    def from_input(cls, row, tracking):
        value = amount(row.get("amount"))
        category = row.get("category")
        mood = row.get("mood") if tracking else None
        spent = day(row.get("date"))
        title = str(row.get("title") or "").strip()
        if not value or category not in CATEGORIES or len(title) > 60:
            raise ValueError("تحقق من الفئة والمبلغ ووصف المصروف.")
        if mood and mood not in MOODS:
            raise ValueError("اختر شعورا من القائمة.")
        if spent > riyadh_today().isoformat():
            raise ValueError("تاريخ المصروف في المستقبل.")
        return cls(amount=value, date=spent, category=category, title=title or category, mood=mood or None)


# A bank's "Amount" may include both money received and money spent.
# Suggest columns, then let the user confirm which side represents spending.
_FIELDS = {
    "date": ("date", "transaction date", "posting date", "value date", "التاريخ", "تاريخ العملية", "تاريخ الحركة", "تاريخ القيد", "تاريخ"),
    "debit": ("debit", "debits", "withdrawals", "withdrawal", "debit amount", "money out", "مدين", "المدين", "المبلغ المدين", "مبلغ مدين", "السحب", "سحب", "مسحوبات", "المسحوبات"),
    "credit": ("credit", "credits", "deposit", "deposits", "credit amount", "money in", "دائن", "الدائن", "مبلغ دائن", "المبلغ الدائن", "الإيداع", "إيداع", "ايداع", "الإيداعات"),
    "balance": ("balance", "running balance", "available balance", "الرصيد", "رصيد", "الرصيد المتبقي"),
    "amount": ("amount", "transaction amount", "المبلغ", "مبلغ", "مبلغ العملية", "قيمة العملية"),
    "description": ("description", "details", "title", "narration", "transaction details", "الوصف", "البيان", "التفاصيل", "وصف العملية", "تفاصيل العملية"),
    "category": ("category", "الفئة", "التصنيف"),
    "type": ("type", "direction", "dr/cr", "debit/credit", "مدين/دائن", "نوع الحركة", "نوع القيد", "نوع العملية", "transaction type"),
    "currency": ("currency", "العملة", "عملة")
}
_SAR = re.compile(r"(?i)\bSAR\b|ر\s*\.?\s*س\.?|ريال(?: سعودي)?|﷼|\u20c1")
_FOREIGN = re.compile(r"(?i)\b(?:USD|GBP|EUR|AED|KWD|BHD|QAR|EGP)\b|[$€£]|دولار|دينار|درهم|جنيه|يورو|ريال قطري")
_CREDIT = {"cr", "c", "دائن", "الدائن", "credit", "deposit", "إيداع", "ايداع", "وارد", "in"}
_DEBIT = {"dr", "d", "مدين", "المدين", "debit", "withdrawal", "سحب", "خصم", "صادر", "out"}


def _text(value):
    if value is None:
        return ""
    return re.sub(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]", "", str(value)).strip()


def _key(value):
    # Allow bilingual headings such as "مدين / Debit (SAR)".
    name = _text(value).casefold().replace("\n", "/")
    name = re.sub(r"[\s_]+", " ", re.sub(r"(?i)\bSAR\b|ر\.س", "", name)).strip(" ()")
    name = re.sub(r"\s*/\s*", "/", name)
    for part in [name, *re.split(r"[/\n]| - ", name)]:
        for key, aliases in _FIELDS.items():
            if part.strip() in aliases:
                return key
    return ""


def _read_table(ext, data):
    if ext == "pdf":
        from statement_pdf import extract_pdf
        return extract_pdf(data)
    if ext == "csv":
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            source = data.decode("cp1256")
        if "\x00" in source:
            raise ValueError("احفظ ملف CSV بترميز UTF-8.")
        sample = source.splitlines()[:30]
        sep = max(",;\t", key=lambda c: sum(c in line for line in sample))
        stream = csv.reader(StringIO(source), delimiter=sep, strict=True)
        return _bounded_rows(stream)
    if ext == "xls":
        import xlrd
        with xlrd.open_workbook(file_contents=data, on_demand=True) as book:
            sh = book.sheet_by_index(0)
            if sh.nrows > 1050 or sh.ncols > 60:
                raise ValueError("اختر كشفا أقصر لا يتجاوز 1000 عملية و60 عمودا.")
            return [[xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == xlrd.XL_CELL_DATE
                     else c.value for c in sh.row(i)] for i in range(sh.nrows)]
    from openpyxl import load_workbook
    with ZipFile(BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > 12_000_000:
            raise ValueError("محتوى ملف Excel كبير. اختر فترة أقصر.")
    book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        sh = book.worksheets[0]
        if (sh.max_column or 0) > 60 or (sh.max_row or 0) > 1050:
            raise ValueError("اختر كشفا أقصر لا يتجاوز 1000 عملية و60 عمودا.")
        sh.reset_dimensions()
        return _bounded_rows(sh.iter_rows(values_only=True))
    finally:
        book.close()


def _bounded_rows(stream):
    rows = []
    for row in stream:
        if len(rows) >= 1050 or len(row) > 60:
            raise ValueError("اختر كشفا أقصر لا يتجاوز 1000 عملية و60 عمودا.")
        rows.append(row)
    return rows


def _signed_amount(raw):
    s = _SAR.sub("", _text(raw)).strip().replace("٫", ".").replace("٬", ",").replace("−", "-")
    if s in ("", "-", "—"):
        return 0
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    elif s.endswith("-"):
        s = "-" + s[:-1].strip()
    if not re.fullmatch(r"[+-]?\s*(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", s):
        raise ValueError("راجع المبلغ وفواصل الآلاف والكسور. المثال الصحيح 1,250.50 ريال.")
    value = amount(s.lstrip("+-").strip().replace(",", ""))
    return -value if s.startswith("-") else value


def _statement_date(raw, order, excel):
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if excel and isinstance(raw, (float, int)) and 30000 < raw < 80000:
        from openpyxl.utils.datetime import from_excel
        return from_excel(raw).date()
    s = _text(raw)
    m = re.fullmatch(r"(\d{1,4})[/-](\d{1,2})[/-](\d{1,4})(?:[ T]\d\d?:\d\d(?::\d\d)?)?", s)
    if m:
        a, b, c = m.groups()
        try:
            if len(a) == 4:
                return date(int(a), int(b), int(c))
            if len(c) == 4:
                return date(int(c), int(a), int(b)) if order == "mdy" else date(int(c), int(b), int(a))
        except ValueError:
            pass
    raise ValueError("راجع التاريخ وترتيب اليوم والشهر. استخدم تاريخا ميلاديا مثل 2025-04-23.")


def statement(filename, data, mapping=None):
    """Inspect the file or preview expenses. Neither operation writes to SQLite."""
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ("xlsx", "xls", "csv", "pdf"):
        raise ValueError("اختر كشفا بصيغة PDF أو Excel ‏(XLSX أو XLS) أو CSV.")
    if not data or len(data) > 2_000_000:
        raise ValueError("اختر ملفا غير فارغ لا يتجاوز 2 ميجابايت.")
    if mapping is None:
        mapping = {}
    if not isinstance(mapping, dict):
        raise ValueError("راجع اختيارات الأعمدة.")
    try:
        raw = _read_table(ext, data)
    except ValueError as exc:
        if str(exc) and "\u0600" <= str(exc)[0] <= "\u06ff":
            raise
        raise ValueError("تعذر قراءة الملف. تأكد من صيغته ومن أنه غير محمي بكلمة مرور.") from None
    except Exception:
        raise ValueError("تعذر قراءة الملف. تأكد من صيغته ومن أنه غير محمي بكلمة مرور.") from None
    if len(raw) < 2:
        raise ValueError("لم نجد جدولا فيه عناوين وعمليات. في Excel ضع الكشف في الورقة الأولى.")
    def score(row):
        keys = {_key(v) for v in row} - {""}
        return len(keys) + 3 * ("date" in keys) + 3 * bool(keys & {"amount", "debit"})
    start = max(range(min(50, len(raw)-1)), key=lambda i: score(raw[i]))
    if mapping.get("header"):
        number = str(mapping["header"])
        if not number.isdecimal() or not 1 <= int(number) <= min(50, len(raw)-1):
            raise ValueError("اختر رقم صف العناوين من أول 50 صفا في الملف.")
        start = int(number)-1
    headers = [_text(h)[:80] or f"عمود {n}" for n, h in enumerate(raw[start], 1)]
    if len(headers) < 2:
        raise ValueError("لم نجد عناوين الجدول. ضع عناوين الأعمدة في الصف الأول وافصل أعمدة CSV بفاصلة.")
    keys = [_key(h) for h in headers]
    def find(key):
        return keys.index(key) if keys.count(key) == 1 else None
    debit = find("debit")
    cost = debit if debit is not None else find("amount")
    rows = [(i, row) for i, row in enumerate(raw[start+1:], start+2) if any(_text(v) for v in row)]
    if not rows or len(rows) > 1000:
        raise ValueError("اختر كشفا فيه من عملية واحدة إلى 1000 عملية.")
    def cell(row, idx):
        return row[idx] if idx is not None and idx < len(row) else ""
    def sample(row):
        return [_text(cell(row, j))[:46] for j in range(len(headers))]
    if not mapping.get("mode"):
        return dict(headers=headers, header=start+1, samples=[sample(row) for _, row in rows[:2]],
                    count=len(rows), source=ext, forbidden=[i for i,k in enumerate(keys) if k in ("credit","balance")],
                    defaults=dict(date=find("date"), amount=cost, description=find("description"),
                                  category=find("category"), direction=find("type"),
                                  mode="debit" if debit is not None else ""))
    def column(key, required=False):
        idx = mapping.get(key)
        if idx in (None, "") and not required:
            return None
        if not str(idx).isdecimal() or not 0 <= int(idx) < len(keys):
            raise ValueError("اختر الأعمدة المطلوبة من القائمة.")
        return int(idx)
    mode = mapping["mode"]
    when, cost = column("date", True), column("amount", True)
    note, kind = column("description"), column("category")
    direction = column("direction", True) if mode == "type" else None
    currency = find("currency")
    chosen = [c for c in (when, cost, note, kind, direction) if c is not None]
    if len(set(chosen)) != len(chosen):
        raise ValueError("اختر عمودا مختلفا لكل حقل.")
    if mode not in ("negative", "positive", "debit", "type") or keys[cost] in ("credit", "balance", "currency", "date"):
        raise ValueError("اختر مبلغ العملية أو عمود المدين. لا تستخدم الرصيد أو الدائن.")
    if _FOREIGN.search(headers[cost]):
        raise ValueError("اختر عمود المبالغ بالريال السعودي فقط.")
    if ext == "pdf" and (cost != (debit if debit is not None else find("amount")) or when != find("date")):
        raise ValueError("استخدم عمودي التاريخ ومبلغ العملية المستخرجين من ملف PDF.")
    result = []
    skipped = future = 0
    sign = None
    today = riyadh_today()
    if keys.count("credit") > 1 or keys.count("currency") > 1:
        raise ValueError("تكرر عمود الدائن أو العملة. اختر كشف حساب واحد بعملة واحدة.")
    for index, row in rows:
        try:
            if len(row) > len(headers) and any(_text(v) for v in row[len(headers):]):
                raise ValueError("عدد الخانات أكبر من عدد العناوين. راجع الفواصل.")
            raw_date = cell(row, when)
            if _text(raw_date).casefold() in {"closing balance", "opening balance", "total", "الإجمالي", "الرصيد الافتتاحي", "الرصيد الختامي"}:
                skipped += 1
                continue
            cur = _text(cell(row, currency))
            if cur and _SAR.fullmatch(cur) is None:
                raise ValueError("الكشف يحتوي على عملة أخرى. اختر عمليات بالريال السعودي فقط.")
            value = _signed_amount(cell(row, cost))
            if not value:
                if not _text(cell(row, cost)) and not _text(cell(row, find("credit"))):
                    raise ValueError("المبلغ فارغ. راجع عمود المصروفات.")
                continue
            # If the file explicitly marks a row as a credit, a sign choice cannot override it.
            if mode != "type" and _text(cell(row, find("type"))).casefold() in _CREDIT:
                if mode == "debit" or (mode == "positive") == (value > 0):
                    raise ValueError("هذا المبلغ دائن. اختر طريقة «عمود آخر يحدد مدين أو دائن».")
                continue
            if mode == "debit":
                if sign is not None and sign != (value > 0):
                    raise ValueError("يوجد موجب وسالب في العمود. حدّد إشارة المصروف أو اختر عمود نوع العملية.")
                sign = value > 0
            if mode == "type":
                side = _text(cell(row, direction)).casefold()
                if side not in (_CREDIT | _DEBIT):
                    raise ValueError("لم نعرف اتجاه العملية. اختر عمود مدين ودائن أو حدّد إشارة المصروف.")
                if side in _CREDIT:
                    continue
            if (mode == "negative" and value > 0) or (mode == "positive" and value < 0):
                continue
            if keys[cost] == "debit" and _signed_amount(cell(row, find("credit"))):
                raise ValueError("وجدنا مبلغا في المدين والدائن معا. راجع العملية.")
            stamp = _statement_date(raw_date, mapping.get("order"), ext in ("xls", "xlsx"))
            if stamp > today:
                future += 1
                continue
            label = " ".join(_text(cell(row, note)).split())[:60]
            category = _text(cell(row, kind))
            if category not in CATEGORIES:
                keywords = {"طعام": ("مطعم", "بقالة", "مقهى", "قهوة", "cafe", "food"),
                            "نقل": ("وقود", "أوبر", "بنزين", "uber", "taxi"),
                            "صحة": ("صيدلية", "مستشفى", "pharmacy"), "تعليم": ("مدرسة", "كتب"),
                            "تسوق": ("متجر", "ملابس", "store"), "فواتير": ("فاتورة", "كهرباء")}
                category = next((k for k, words in keywords.items() if any(w in label.lower() for w in words)), "أخرى")
            item = asdict(Expense.from_input(dict(amount=Decimal(abs(value))/100, category=category, date=stamp, title=label), False))
            item["amount"] = f"{abs(value)//100}.{abs(value)%100:02d}"
            result.append(item)
        except ValueError as error:
            ref = f"العملية {index-1}" if ext == "pdf" else f"السطر {index}"
            raise ValueError(f"{ref} — {error}") from None
    if not result and future:
        raise ValueError("تواريخ المصروفات في المستقبل. راجع ترتيب الشهر واليوم.")
    if not result:
        raise ValueError("ما وجدنا مصروفات بهذه الاختيارات. راجع عمود المبلغ وطريقة تمييز المصروف.")
    return dict(rows=result, excluded=len(rows)-len(result), summaries=skipped, future=future)


def money(halalas):
    return f"{halalas / 100:,.2f}".rstrip("0").rstrip(".")


def advice_budget(data):
    """The only financial fields shared on a monthly recommendation request."""
    top = next(iter(data["categories"]), None)
    return dict(income=data["plan"]["salary"] / 100, commitments=data["fixed"] / 100,
                recorded_expenses=data["spent"] / 100, remaining=data["left"] / 100,
                largest_category=top, largest_category_amount=data["categories"].get(top, 0) / 100)


def budget_key(data):
    return hashlib.sha256(json.dumps(advice_budget(data), sort_keys=True).encode()).hexdigest()


def summary(plan, items, result, offers, threshold, monthly=None):
    profile = FinancialProfile(**plan)
    fixed = profile.commitments
    spent = sum(item["amount"] for item in items)
    available = profile.available
    left = available - spent
    categories, moods = {}, {}
    marked = 0
    for item in items:
        category = item["category"]
        categories[category] = categories.get(category, 0) + item["amount"]
        if item["mood"]:
            marked += 1
            mood = item["mood"]
            moods[mood] = moods.get(mood, 0) + item["amount"]
    categories = dict(sorted(categories.items(), key=lambda pair: -pair[1]))
    totals = dict(plan=asdict(profile), fixed=fixed, spent=spent, left=left, categories=categories)
    stale = False
    if result and monthly:
        stale = monthly["key"] != budget_key(totals)
        if not stale:
            result = dict(result, recommendations=monthly["recommendations"])
    alert = ""
    if left < 0:
        alert = f"تجاوزت مصروفاتك والتزاماتك الدخل بمقدار {money(-left)} ريال."
    elif available > 0 and spent * 100 >= threshold * available:
        alert = f"استهلكت {spent / available:.0%} من المتاح بعد الالتزامات."
    elif fixed and available == 0:
        alert = "تغطي الالتزامات كامل دخلك لهذا الشهر."
    tips = []
    if categories:
        top = next(iter(categories))
        tips.append(f"أكثر ما أنفقت عليه هذا الشهر كان ضمن فئة «{top}» بمبلغ {money(categories[top])} ريال.")
    if result:
        tips.extend(result["recommendations"]["tips"])
    else:
        # Financial-only accounts use non-emotional Nemotron text, with no survey or API request.
        menu = packaged_menu()
        if left <= 0:
            tips.extend([menu["expenses"]["1"], "راجع الالتزامات قبل تحديد مبلغ للادخار في الشهر المقبل."])
        elif alert:
            tips.extend([menu["budget"]["budget_inconsistent"],
                         f"تبقى لديك {money(left)} ريال. احسب ما تحتاجه حتى نهاية الشهر قبل تحديد مبلغ الادخار."])
        else:
            tips.extend([menu["budget"]["budget_followed"],
                         "بعد حجز المصروفات المتوقعة حتى نهاية الشهر، حدد مبلغا للادخار من الفائض."])
        tips.append(menu["shopping"]["never"])
    if moods and marked >= 2:
        top_mood = max(moods, key=moods.get)
        tips.append(f"بلغ إنفاقك المسجل عند الشعور ب{('ال' + top_mood) if top_mood == 'ملل' else {'سعيد':'السعادة','حزين':'الحزن','متوتر':'التوتر'}[top_mood]} {money(moods[top_mood])} ريال. قارن عدد العمليات ومبالغها.")
    eligible = [offer for offer in offers if offer["net"] <= left and offer["active"]]
    return dict(**totals, available=available, alert=alert, advice_stale=stale,
                moods=moods, marked=marked, tips=tips, result=result, offers=eligible)


def monthly_pdf(data):
    pdf = new_document()
    pdf.set_title("تقرير رفد المالي الشهري")
    pdf.add_page()
    pdf.image(str(ROOT / "refd-mark.png"), x=165, y=12, w=24)

    def line(value, size=11, color=TEXT, height=8, width=176):
        pdf.set_x(17)
        pdf.set_font("NotoArabic", size=size)
        pdf.set_text_color(*color)
        pdf.multi_cell(width, height, str(value), align="R", new_x="LMARGIN", new_y="NEXT")

    line("تقرير رفد المالي الشهري", 20, GREEN, 12, 139)
    line(f'{data["name"][:22]}   |   {data["month"]}' + ("   |   حساب تجريبي" if data["demo"] else ""), 11, GREEN, 9, 139)
    pdf.set_y(42)
    pdf.set_draw_color(*GOLD)
    pdf.line(17, 40, 193, 40)
    line(f'الدخل {money(data["plan"]["salary"])} ريال     |     الالتزامات {money(data["fixed"])} ريال')
    line(f'المصروفات اليومية {money(data["spent"])} ريال     |     المتبقي {money(data["left"])} ريال', 13, GREEN, 10)
    if data["alert"]:
        line(data["alert"], 11, (155, 70, 30))

    def breakdown(title, amounts):
        if not amounts:
            return
        if pdf.will_page_break(22 + 9 * len(amounts)):
            pdf.add_page()
        line(title, 14, GREEN, 11)
        total = sum(amounts.values())
        for name, value in amounts.items():
            y = pdf.get_y()
            pdf.set_fill_color(*PALE)
            pdf.rect(17, y + 3, 80, 3, "F")
            pdf.set_fill_color(*GREEN)
            pdf.rect(97 - 80 * value / total, y + 3, 80 * value / total, 3, "F")
            line(f"{name}     {money(value)} ريال   ({value / total:.0%})", 10, TEXT, 7.5)

    breakdown("توزيع المصروفات اليومية", data["categories"])
    breakdown("الإنفاق حسب الشعور المسجل", data["moods"])
    if pdf.will_page_break(36):
        pdf.add_page()
    if data["result"]:
        result = data["result"]
        line("قراءة في عاداتك", 14, GREEN, 11)
        line("تشير إجاباتك إلى احتمال تكرار صعوبة تغطية المصاريف في نهاية الشهر." if result["spending"]
             else "تشير إجاباتك إلى أن صعوبة تغطية المصاريف قد تكون أقل تكرارا.")
        line(f'تأثير المزاج في نمط الشراء لدى المجموعة المشابهة لإجاباتك {result["mood_level"]}.')
    if pdf.will_page_break(13 + len(data["tips"])*9):
        pdf.add_page()
    line("توصياتك", 14, GREEN, 11)
    for tip in data["tips"]:
        line(tip, 10.5, TEXT, 7)
    if data["offers"]:
        def offer_row(values, background, color):
            pdf.set_fill_color(*background)
            pdf.set_text_color(*color)
            pdf.set_x(17)
            for value, width in zip(values, (51, 40, 23, 62)):
                pdf.set_font("NotoArabic", size=9.5)
                if pdf.get_string_width(value) > width-3:
                    pdf.set_font("NotoArabic", size=max(6, 9.5*(width-3)/pdf.get_string_width(value)))
                while len(value)>2 and pdf.get_string_width(value)>width-3:
                    value=value[:-2]+"…"
                pdf.cell(width, 8, value, align="C", fill=True)
            pdf.ln(8)

        if pdf.will_page_break(20 + min(6,len(data["offers"]))*8):
            pdf.add_page()
        line("عروض تناسب المتبقي من ميزانيتك", 14, GREEN, 11)
        for index, offer in enumerate(data["offers"]):
            if index == 0 or pdf.will_page_break(8):
                if index:
                    pdf.add_page()
                offer_row(("الرمز", "السعر بالريال", "الخصم", "المنتج"), GREEN, (255,255,255))
            label = "تجريبي · " if offer["example"] else ""
            offer_row((offer["code"], money(offer["net"]), f'{offer["discount"]}%', label+offer["title"]),
                      PALE if index%2==0 else (255,255,255), TEXT)
    return bytes(pdf.output())
