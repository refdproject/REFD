"""Monthly budget, statement review and the participant's Arabic PDF."""
import csv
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


def statement(filename, data):
    """Read in memory only. The user confirms extracted debits before storage."""
    try:
        if filename.lower().endswith(".xlsx"):
            from openpyxl import load_workbook
            with ZipFile(BytesIO(data)) as archive:
                if sum(info.file_size for info in archive.infolist()) > 12_000_000:
                    raise ValueError
            book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
            try:
                rows = list(book.active.iter_rows(max_row=502, max_col=24, values_only=True))
            finally:
                book.close()
        elif filename.lower().endswith(".csv"):
            sample = data.decode("utf-8-sig")
            delimiter = ";" if sample.splitlines()[0].count(";") > sample.splitlines()[0].count(",") else ","
            rows = list(csv.reader(StringIO(sample), delimiter=delimiter))
        else:
            raise ValueError
        headers = [str(k or "").lower().strip() for k in rows[0]]
    except Exception as error:
        raise ValueError("تعذر فتح الكشف. اختر ملف Excel بصيغة XLSX أو CSV بترميز UTF-8.") from error

    def column(*names):
        return next((headers.index(name) for name in names if name in headers), None)

    when = column("date", "transaction date", "التاريخ", "تاريخ العملية")
    cost = column("debit", "مدين", "المبلغ المدين", "amount", "المبلغ")
    note = column("description", "title", "الوصف", "البيان")
    kind = column("category", "الفئة", "التصنيف")
    if when is None or cost is None:
        raise ValueError("الكشف يحتاج عمود التاريخ وعمود المبلغ أو مدين. حمل النموذج للمثال.")
    result = []
    for index, row in enumerate(rows[1:], 2):
        if not any(v is not None and str(v).strip() for v in row):
            continue
        if index > 501:
            raise ValueError("الحد الأقصى 500 سطر لكل كشف.")
        try:
            value = row[cost]
            if value in (None, "") or not amount(value):
                continue
            stamp = row[when]
            if isinstance(stamp, datetime):
                stamp = stamp.date()
            if isinstance(stamp, str) and "/" in stamp:
                stamp = datetime.strptime(stamp.strip(), "%d/%m/%Y").date()
            label = str(row[note] or "").strip() if note is not None and note < len(row) else ""
            category = row[kind] if kind is not None and kind < len(row) else None
            if category not in CATEGORIES:
                keywords = {"طعام": ("مطعم", "بقالة", "مقهى", "قهوة", "cafe", "food"),
                            "نقل": ("وقود", "أوبر", "بنزين", "uber", "taxi"),
                            "صحة": ("صيدلية", "مستشفى", "pharmacy"), "تعليم": ("مدرسة", "كتب"),
                            "تسوق": ("متجر", "ملابس", "store"), "فواتير": ("فاتورة", "كهرباء")}
                category = next((k for k, words in keywords.items() if any(w in label.lower() for w in words)), "أخرى")
            item = asdict(Expense.from_input(dict(amount=value, category=category, date=stamp, title=label), False))
            item["amount"] = f"{item['amount'] / 100:.2f}"
            result.append(item)
        except (ValueError, IndexError) as error:
            raise ValueError(f"راجع السطر {index}. استخدم مبالغ المصروفات الموجبة وتاريخا صحيحا.") from error
    if not result:
        raise ValueError("لم نجد مصروفات في الكشف.")
    return result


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
