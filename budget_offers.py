"""Classify each demonstration offer against the user's budget for one purchase."""
from decimal import Decimal


DEMO_OFFERS = (
    ("سلة مواد غذائية", 50, 10),
    ("ملحق إلكتروني", 150, 20),
)


def budget_offers(budget):
    limit = None if budget is None else Decimal(str(budget))
    if limit is not None and (not limit.is_finite() or limit < 0):
        raise ValueError("Purchase budget must be a nonnegative amount.")
    rows = []
    for name, price, discount in DEMO_OFFERS:
        after = Decimal(price) * (100 - discount) / 100
        status = "لم تحدد ميزانية"
        if limit is not None:
            status = "ضمن الميزانية" if after <= limit else "يتجاوز الميزانية"
        rows.append({"العرض": name, "قبل الخصم": str(price), "الخصم": f"{discount}%",
                     "بعد الخصم": f"{after:g}", "التصنيف": status})
    return rows


def budget_caption(budget):
    if budget is None:
        return "السعر بالريال. يتطلب تحديد الملاءمة معرفة المبلغ المتاح للشراء."
    return f"الميزانية المتاحة: {budget:,.2f} ريال. يقارن سعر كل عرض على حدة بهذا المبلغ."
