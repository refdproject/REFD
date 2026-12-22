"""Illustrative seasonal offers for the REFD presentation."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import NamedTuple


class Offer(NamedTuple):
    occasion: str
    store_type: str
    item: str
    price: int
    discount: int
    code: str
    start: date
    end: date

    @property
    def final_price(self):
        return Decimal(self.price) * (100 - self.discount) / 100


# Sample campaign windows, prices and coupons for the university demonstration.
CATALOG = (
    Offer("اليوم الوطني", "متجر مواد غذائية", "السلة الغذائية", 50, 10, "DEMO-FOOD10",
          date(2026, 9, 20), date(2026, 9, 26)),
    Offer("الجمعة البيضاء", "متجر إلكترونيات", "الملحق الإلكتروني", 150, 20, "DEMO-TECH20",
          date(2026, 11, 24), date(2026, 11, 30)),
)
COLUMNS = ("المناسبة", "نوع المتجر", "الخصم", "الكود")


def riyadh_today():
    return datetime.now(timezone(timedelta(hours=3))).date()


def select_offers(budget=None, category=None, on_date=None):
    limit = None if budget is None else Decimal(str(budget))
    if limit is not None and (not limit.is_finite() or limit < 0):
        raise ValueError("Purchase budget must be a nonnegative amount.")
    return [offer for offer in CATALOG
            if (category is None or offer.store_type == category)
            and (on_date is None or offer.start <= on_date <= offer.end)
            and (limit is None or offer.final_price <= limit)]


def offer_rows(offers):
    return [(o.occasion, o.store_type, f"{o.discount}%", o.code) for o in offers]


def offer_caption(budget, on_date):
    scope = "معاينة مناسبات مختلفة" if on_date is None else f"العروض السارية في {on_date.isoformat()}"
    limit = "" if budget is None else f" | ميزانية الشراء: {budget:,.2f} ريال"
    return scope + limit


def offer_note(offers):
    if not offers:
        return "لا يوجد عرض تجريبي يطابق الاختيارات المحددة."
    prices = "، ".join(f"{o.item} {o.final_price:g} ريال" for o in offers)
    return f"السعر بعد الخصم: {prices}."
