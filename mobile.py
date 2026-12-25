"""Run the REFD web app with python mobile.py. Routes coordinate the database and financial services."""
import argparse
import asyncio
import base64
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import unicodedata

from tornado import web
from tornado.httpserver import HTTPServer

from advice import recommendations
from database import DATABASE, Database
from finance import (CATEGORIES, MOODS, Expense, FinancialProfile, advice_budget, amount,
                     budget_key, day, monthly_pdf, statement, summary)
from model import ROOT, predict
from seasonal_offers import riyadh_today


# Never store the password or place it in a link.
ADMIN_SALT = bytes.fromhex("a587781956c824bf6a2b4918fb20cf80")
ADMIN_VERIFIER = bytes.fromhex("e4a471881037b14f2443ee22056401b5b435df3c5c2852c4e55f5feaf93a14b8")


async def verify_admin_login(data):
    name, password = data.get("username"), data.get("password")
    error = "اسم المستخدم أو كلمة المرور غير صحيحة."
    if (not isinstance(name, str) or name.strip().lower() != "admin"
            or not isinstance(password, str) or not 5 <= len(password) <= 128):
        raise ValueError(error)
    verifier = await asyncio.to_thread(password_hash, password, ADMIN_SALT)
    if not hmac.compare_digest(verifier, ADMIN_VERIFIER):
        raise ValueError(error)


def initialize():
    Database.initialize(DATABASE)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


# The browser mirrors these checks for instant feedback. Enforce them here as well.
_COMMON_BASES = frozenset({
    "password", "passw0rd", "p@ssword", "p@ssw0rd", "passwords", "qwerty",
    "qwertyuiop", "asdfghjkl", "qwertyui", "qwertyuiopasdfghjkl", "qweasd", "qazwsx",
    "qwerty123", "1q2w3e4r", "1qaz2wsx", "zxcvbnm", "abc", "abcabc",
    "abcd", "admin", "administrator", "welcome", "letmein", "iloveyou",
    "football", "monkey", "sunshine", "princess", "changeme", "refd",
    "رفد", "كلمةالمرور", "كلمهمرور", "كلمةمرور", "كلمهالمرور", "باسورد",
    "الباسورد",
})
_SEQUENCES = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm",
              "ابتثجحخدذرزسشصضطظعغفقكلمنهوي")


def _password_key(value):
    # Only normalize for comparisons. Never change the secret used for verification.
    folded = unicodedata.normalize("NFKC", value).lower().translate(
        str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    text = "".join(c for c in folded if not c.isspace() and unicodedata.category(c) != "Cf")
    start, end = 0, len(text)
    while start < end and unicodedata.category(text[start])[0] in "PS":
        start += 1
    while end > start and unicodedata.category(text[end-1])[0] in "PS":
        end -= 1
    return text[start:end] or text


_BLOCKED = frozenset(json.loads((ROOT / "web" / "password-checks.json").read_text(encoding="ascii")))


def check_registration_password(password, name, email):
    if not isinstance(password, str) or not 15 <= len(password) <= 128:
        raise ValueError("اكتب كلمة مرور من 15 إلى 128 حرفًا.")
    key = _password_key(password)
    base = key
    while base and (base[-1] in "0123456789" or unicodedata.category(base[-1])[0] in "PS"):
        base = base[:-1]
    variants = {key, base} - {""}
    if _password_key(name) in variants:
        raise ValueError("اختر كلمة مرور تختلف عن اسمك.")
    if any(_password_key(item) in variants for item in (email, email.partition("@")[0])):
        raise ValueError("اختر كلمة مرور تختلف عن بريدك الإلكتروني.")
    sequence = any(key in row * 2 or key in row[::-1] * 2 for row in _SEQUENCES)
    if not key or sequence or key in (key + key)[1:-1]:
        raise ValueError("تجنّب التكرار والتسلسل الواضح.")
    tokens = {unicodedata.normalize("NFKC", password).lower(), key}
    if len(base) >= 4:
        tokens.add(base)
    if variants & _COMMON_BASES or any(
            hashlib.sha256(t.encode("utf-8")).hexdigest()[:32] in _BLOCKED for t in tokens):
        raise ValueError("اختر كلمة مرور أخرى. هذه الكلمة شائعة أو معروفة من تسريبات سابقة.")


def clean(value, maximum=60):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= maximum:
        raise ValueError("تحقق من الحقول المطلوبة وأطوالها.")
    return value.strip()


def month_of(value):
    today = riyadh_today().isoformat()[:7]
    if not value:
        return today
    if not re.fullmatch(r"\d{4}-\d{2}", value) or value > today:
        raise ValueError("اختر شهرا حتى الشهر الحالي.")
    return day(value + "-01")[:7]


def analyze(answers, online):
    if not isinstance(answers, dict):
        raise ValueError("أكمل الأسئلة السلوكية السبعة.")
    try:
        prediction = predict(answers)
    except (ValueError, TypeError):
        raise ValueError("حدد إجابة لكل سؤال سلوكي.") from None
    prediction["recommendations"] = recommendations(prediction, answers, offline=not online)
    return {"answers": answers, "result": prediction}


def catalog(db):
    today = riyadh_today().isoformat()
    offers = db.offers()
    for entry in offers:
        entry["net"] = (entry["price"] * (100 - entry["discount"]) + 50) // 100
        entry["active"] = entry["start"] <= today <= entry["end"]
    return offers


def dashboard(db, user, month):
    uid = user["id"]
    profile = json.loads(user["profile"] or "{}")
    analysis = json.loads(user["insight"] or "{}")
    offers = catalog(db)
    threshold = db.threshold()
    data = dict(name=user["name"], demo=bool(user["demo_until"]), admin=bool(user["admin"]),
                profile=profile, answers=analysis.get("answers"), month=month, today=riyadh_today().isoformat(),
                catalog=offers, threshold=threshold, choices=CATEGORIES)
    if user["admin"]:
        data.update(db.activity_page())
        data["accounts"] = db.count_accounts()
        data["tables"] = db.table_counts()
        data["checkedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not profile:
        return data
    plan = db.plan_for(uid, month)
    items = db.monthly_expenses(uid, month)
    data.update(summary(plan, items, analysis.get("result"), offers, threshold,
                        analysis.get("monthly", {}).get(month)))
    if data["answers"]:
        data["previewKey"] = digest(month + budget_key(data) + json.dumps(data["answers"], sort_keys=True))
    data["items"] = items
    return data


async def refresh_advice(db, token, month, preview_key=None):
    user = db.session_user(digest(token))
    if not user:
        raise web.HTTPError(401)
    analysis = json.loads(user["insight"] or "{}")
    if not analysis.get("answers"):
        raise ValueError("فعل تحليل عادات الشراء من الإعدادات أولا.")
    snapshot = dashboard(db, user, month)
    if preview_key is not None and preview_key != snapshot["previewKey"]:
        return "تغيرت بياناتك. راجع الملخص الجديد قبل الإرسال."
    # Keep the trained predictions fixed. No write lock while the provider responds.
    advice = await asyncio.to_thread(recommendations, analysis["result"], analysis["answers"],
                                     budget=advice_budget(snapshot))
    if advice["source"] != "live_nemotron":
        reason = advice.get("live_status")
        problem = {
            "missing_key": "خدمة التوصيات غير مفعلة على الخادم.",
            "key": "تعذر التحقق من مفتاح خدمة التوصيات.",
            "denied": "رفض مزود الخدمة طلب التوصيات.",
            "credits": "رصيد خدمة التوصيات غير كاف.",
            "rate": "بلغت خدمة التوصيات حد الطلبات المتاح. حاول لاحقا.",
            "busy": "خدمة التوصيات مشغولة الآن. حاول لاحقا.",
            "timeout": "تأخر رد Nemotron. حاول لاحقا.",
            "network": "تعذر الاتصال بخدمة التوصيات.",
            "format": "لم نستلم ثلاث نصائح بالصيغة المطلوبة.",
        }.get(reason, "خدمة التوصيات غير متاحة الآن.")
        return problem + " أبقينا التوصيات السابقة."
    db.begin_write()
    current = db.session_user(digest(token))
    if not current:
        raise web.HTTPError(401)
    key = budget_key(snapshot)
    if current["insight"] != user["insight"] or key != budget_key(dashboard(db, current, month)):
        return "تغيرت بياناتك أثناء الطلب. حدث التوصيات من جديد."
    analysis.setdefault("monthly", {})[month] = {"key": key, "recommendations": advice}
    db.update_insights(user["id"], analysis)
    db.record("تحديث توصيات الشهر")
    return "تم تحديث التوصيات بناء على ميزانية الشهر."


def store_profile(db, uid, data, month, analysis):
    profile = dict(marital=data.get("marital"), dependents=int(data.get("dependents", -1)), tracking=bool(analysis))
    if profile["marital"] not in ("أعزب", "متزوج", "مطلق", "أرمل", "أخرى") or not 0 <= profile["dependents"] <= 99:
        raise ValueError("راجع الحالة الاجتماعية وعدد المعالين.")
    plan = FinancialProfile.from_input(data)
    db.save_profile(uid, month, profile, asdict(plan), analysis)


def save_expenses(db, uid, data, tracking):
    rows = data["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("حدد من عملية إلى 1000 عملية.")
    added = 0
    occurrences = {}
    for row in rows:
        item = Expense.from_input(row, tracking)
        if data.get("imported"):
            signature = digest(json.dumps([item.date, item.amount, item.title]))
            occurrences[signature] = occurrences.get(signature, 0) + 1
            reference = f"import:{signature}:{occurrences[signature]}"
        else:
            reference = "manual:" + clean(row["reference"], 80)
        added += db.add_expense(uid, item, reference)
    if added:
        db.record("استيراد كشف" if data.get("imported") else "إضافة مصروف")
    if added == len(rows):
        return "تم حفظ المصروف" if added == 1 else f"تم حفظ العمليات المحددة ({added})"
    return f"تم حفظ {added} من أصل {len(rows)} وتجاهل العمليات المكررة"


def record_id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", str(value)) or int(value) > 2**63 - 1:
        raise ValueError("حدّث الصفحة وحاول مرة أخرى.")
    return int(value)


def percentage(value):
    raw = str(value).strip()
    if not raw.isdecimal() or len(raw) > 3 or not 1 <= int(raw) <= 100:
        raise ValueError("أدخل نسبة مئوية بعدد صحيح من 1 إلى 100.")
    return int(raw)


def admin_change(db, data):
    if data["task"] == "threshold":
        value = percentage(data["threshold"])
        previous = db.threshold()
        if value == previous:
            return f"حد التنبيه مضبوط على {value}٪ بالفعل."
        db.set_threshold(value)
        db.record(f"تغيير حد التنبيه من {previous}٪ إلى {value}٪")
        return f"تم ضبط حد التنبيه على {value}٪."
    elif data["task"] == "remove":
        title = db.remove_offer(record_id(data["id"]))
        event = f"حذف عرض «{title}»"
    elif data["task"] == "offer":
        offer_id = record_id(data["id"]) if "id" in data else None
        start, end = day(data["start"]), day(data["end"])
        if start > end:
            raise ValueError("تاريخ نهاية العرض يسبق تاريخ بدايته.")
        discount = percentage(data["discount"])
        code = clean(data["code"], 30)
        if not re.fullmatch("[a-zA-Z0-9_-]+", code):
            raise ValueError("استخدم حروفًا إنجليزية أو أرقامًا أو شرطة (-) أو شرطة سفلية (_) لرمز الخصم.")
        price = amount(data["price"])
        if not price:
            raise ValueError("أدخل سعرًا أكبر من صفر.")
        title = clean(data["title"])
        db.save_offer(clean(data["occasion"]), start, end, title, code, price, discount, offer_id)
        event = f"تعديل عرض «{title}»" if offer_id else f"إضافة عرض «{title}»"
    else:
        raise ValueError("اختر إجراء صالحا.")
    db.record(event)
    return f"تم {event}."


class API(web.RequestHandler):
    def local_accounts(self):
        # Direct loopback server only. Local Streamlit tests can opt in on the server.
        return (self.request.remote_ip in ("127.0.0.1", "::1") and
                (self.settings.get("local_accounts", False) or os.environ.get("REFD_LOCAL_ACCOUNTS") == "1"))

    def set_default_headers(self):
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("X-Frame-Options", "DENY")

    def write_error(self, status_code, **kwargs):
        self.finish(dict(error="انتهت الجلسة. سجل دخولك من جديد." if status_code == 401 else
                         "تعذر تنفيذ الطلب. راجع البيانات وحاول مرة أخرى."))

    def get(self, action):
        token = self.get_cookie("refd_session", "")
        with Database.open(DATABASE) as db:
            user = db.session_user(digest(token))
            if not user:
                if action == "state":
                    return self.finish(dict(signedIn=False))
                raise web.HTTPError(401)
            try:
                data = dashboard(db, user, month_of(self.get_argument("month", "")))
            except ValueError:
                raise web.HTTPError(400)
            if action == "monthly" and data["profile"]:
                if self.get_argument("format", "") == "json":
                    return self.finish({"pdf": base64.b64encode(monthly_pdf(data)).decode("ascii")})
                self.set_header("Content-Type", "application/pdf")
                self.set_header("Content-Disposition", f'attachment; filename="REFD-{data["month"]}.pdf"')
                return self.finish(monthly_pdf(data))
            if action != "state":
                raise web.HTTPError(404)
            if user["admin"]:
                data["localAccounts"] = self.local_accounts()
            self.finish(data)

    async def sign_in(self, db, action, data):
        now = int(time.time())
        lifetime = 43200
        if action == "adminlogin":
            await verify_admin_login(data)
            lifetime = 3600
        elif action == "demo":
            answers = dict(saving_frequency="rarely", unplanned_purchase_frequency="often",
                           budgeting_habit="no_budget", Discount_influence="always", mood_influence="often",
                           mood_shopping_frequency="sometimes", purchase_regret_frequency="always")
            analysis = None if data.get("financialOnly") else await asyncio.to_thread(analyze, answers, False)
        else:
            email = clean(data["email"], 160).lower()
            password = data.get("password")
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("أدخل بريدًا إلكترونيًا صحيحًا.")
            if action != "register" and (not isinstance(password, str) or not 8 <= len(password) <= 128):
                raise ValueError("أدخل كلمة مرور من 8 إلى 128 حرفًا.")
            if action == "register":
                name = clean(data["name"], 45)
                check_registration_password(password, name, email)
            user = db.user_by_email(email)
            salt = user["salt"] if user else secrets.token_bytes(16)
            verifier = await asyncio.to_thread(password_hash, password, salt)
        db.begin_write()
        db.expire_sessions(now)
        if action == "adminlogin":
            uid = db.discussion_admin()
        elif action == "demo":
            uid = db.create_demo(analysis, now + 43200)
        elif action == "register":
            uid = db.register(email, name, salt, verifier)
        else:
            # A suspension or account replacement may have happened during password checking.
            current = db.user_by_email(email)
            if (not user or not current or current["id"] != user["id"] or current["salt"] != salt
                    or not hmac.compare_digest(current["verifier"], verifier)):
                raise ValueError("البريد أو كلمة المرور غير صحيحة.")
            if not current["is_active"]:
                raise ValueError("الحساب موقوف. تواصل مع إدارة رفد لإعادة تفعيله.")
            uid = current["id"]
        token = secrets.token_urlsafe(32)
        db.start_session(uid, digest(self.get_cookie("refd_session", "")), digest(token), now + lifetime)
        db.record({"demo": "دخول تجريبي", "adminlogin": "دخول الإدارة",
                   "register": "إنشاء حساب جديد"}.get(action, "دخول مستخدم"))
        db.commit()
        self.set_cookie("refd_session", token, httponly=True, samesite="Strict", max_age=lifetime,
                        secure=self.request.protocol == "https")

    async def post(self, action):
        if self.request.headers.get("X-REFD") != "1":
            raise web.HTTPError(403)
        if self.request.headers.get("Origin") not in (None, self.request.protocol + "://" + self.request.host):
            raise web.HTTPError(403)
        try:
            data = {} if action == "preview" else json.loads(self.request.body)
            with Database.open(DATABASE) as db:
                if action in ("register", "login", "demo", "adminlogin"):
                    await self.sign_in(db, action, data)
                    return self.finish({"ok": True})
                token = self.get_cookie("refd_session", "")
                if action in ("admin", "expenses", "mood", "remove", "logout"):
                    # Verify the session and permission inside the same transaction as the write.
                    db.begin_write()
                user = db.session_user(digest(token))
                if not user:
                    raise web.HTTPError(401)
                if user["email"] == "admin" and action not in ("logout", "admin"):
                    raise web.HTTPError(403)
                uid = user["id"]
                profile = json.loads(user["profile"] or "{}")
                message = ""
                if action == "logout":
                    db.end_session(digest(token), user)
                    db.record("تسجيل الخروج")
                    self.clear_cookie("refd_session")
                elif action == "profile":
                    analysis = None
                    if data.get("tracking") is True:
                        previous = json.loads(user["insight"] or "{}")
                        # Earlier clients consented only to sending the survey, never the budget.
                        survey_only = data.get("online") is True and data.get("shareBudget") is not True
                        if data["answers"] == previous.get("answers") and previous and not survey_only:
                            analysis = previous
                        else:
                            analysis = await asyncio.to_thread(analyze, data["answers"], survey_only)
                    db.begin_write()
                    if not db.session_user(digest(token)):
                        raise web.HTTPError(401)
                    month = month_of(data.get("month"))
                    store_profile(db, uid, data, month, analysis)
                    if analysis and data.get("shareBudget") is True:
                        db.commit()
                        message = await refresh_advice(db, token, month)
                elif action == "recommend" and profile.get("tracking") and data.get("shareBudget") is True:
                    message = await refresh_advice(db, token, month_of(data["month"]), data.get("previewKey") or "")
                elif action == "admin" and user["admin"]:
                    if data["task"] == "activity":
                        before = record_id(data["before"]) if "before" in data else None
                        return self.finish(db.activity_page(before))
                    if data["task"] in ("accounts", "disable", "enable", "deleteAccount"):
                        if not self.local_accounts():
                            raise web.HTTPError(403)
                        if data["task"] == "accounts":
                            query = data.get("q", "")
                            if not isinstance(query, str) or len(query) > 160:
                                raise ValueError("أدخل اسم المستخدم أو بريده الإلكتروني.")
                            return self.finish(db.account_page(query.strip(), record_id(data.get("page", 1))))
                        if data.get("confirmed") is not True or not isinstance(data.get("email"), str):
                            raise ValueError("تحقق من البريد الإلكتروني وأكّد الإجراء.")
                        message = db.change_account(uid, record_id(data["id"]), data["email"], data["task"])
                    else:
                        message = admin_change(db, data)
                elif action == "preview" and profile:
                    upload = self.request.files["file"][0]
                    mapping = json.loads(self.get_body_argument("mapping", "{}"))
                    preview = await asyncio.to_thread(statement, upload.filename, upload.body, mapping)
                    return self.finish(preview)
                elif action == "expenses" and profile:
                    message = save_expenses(db, uid, data, profile["tracking"])
                elif action == "mood" and profile.get("tracking"):
                    if data["mood"] not in (*MOODS, None) or not db.set_mood(uid, int(data["id"]), data["mood"]):
                        raise ValueError("راجع العملية والشعور المحدد.")
                    db.record("تعديل الشعور المرتبط بمصروف" if data["mood"] else "إزالة الشعور المرتبط بمصروف")
                    message = "تم تحديث الشعور" if data["mood"] else "تم مسح الشعور"
                elif action == "remove" and profile:
                    db.remove_expense(uid, int(data["id"]))
                else:
                    raise web.HTTPError(403)
                db.commit()
                self.finish(dict(ok=True, message=message))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            self.set_status(400)
            description = str(error)
            self.finish(dict(error=description if re.match("[ء-ي]", description) else "راجع البيانات المدخلة."))


class Landing(web.RequestHandler):
    def get(self):
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")
        self.finish((ROOT / "web" / "index.html").read_bytes())


async def serve(port):
    app = web.Application([
        (r"/", Landing),
        (r"/api/([a-z]+)", API),
        (r"/(?:web/)?(ui\.js|password-checks\.json|zxcvbn\.js|bridge\.js|style\.css|icons\.svg)", web.StaticFileHandler, {"path": str(ROOT / "web")}),
        (r"/(refd-mark\.png)", web.StaticFileHandler, {"path": str(ROOT)}),
        (r"/(NotoSansArabic\.ttf)", web.StaticFileHandler, {"path": str(ROOT / "fonts")}),
    ], local_accounts=True)
    HTTPServer(app, max_body_size=2_200_000).listen(port, address="127.0.0.1")
    print(f"REFD  http://127.0.0.1:{port}", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--admin", help="Grant administrator access to a registered local email")
    args = parser.parse_args()
    initialize()
    if args.admin:
        with Database.open(DATABASE) as db:
            if not db.grant_admin(args.admin.strip().lower()):
                parser.error("Register this email first.")
    try:
        asyncio.run(serve(args.port))
    except KeyboardInterrupt:
        pass
