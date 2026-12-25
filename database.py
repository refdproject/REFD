"""SQLite storage for REFD. Each request gets its own transaction and connection."""
from contextlib import closing, contextmanager
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sqlite3
import time

from seasonal_offers import CATALOG, riyadh_today

DATABASE = Path(os.environ.get("REFD_DATABASE") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "REFD-Local" / "mobile.sqlite3")
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT, salt BLOB, verifier BLOB,
 profile TEXT, analysis TEXT, demo_until INTEGER, admin INTEGER DEFAULT 0,
 is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, uid INTEGER REFERENCES users ON DELETE CASCADE, expires INTEGER);
CREATE TABLE IF NOT EXISTS plans(
 uid INTEGER REFERENCES users ON DELETE CASCADE, month TEXT, body TEXT, PRIMARY KEY(uid,month));
CREATE TABLE IF NOT EXISTS expenses(
 id INTEGER PRIMARY KEY, uid INTEGER REFERENCES users ON DELETE CASCADE, date TEXT,
 category TEXT, amount INTEGER, title TEXT, mood TEXT, reference TEXT, UNIQUE(uid,reference));
CREATE INDEX IF NOT EXISTS monthly ON expenses(uid,date);
CREATE TABLE IF NOT EXISTS occasions(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
 UNIQUE(name,start,end), CHECK(start<=end));
CREATE TABLE IF NOT EXISTS offers(
 id INTEGER PRIMARY KEY, occasion_id INTEGER NOT NULL REFERENCES occasions,
 title TEXT, code TEXT UNIQUE, price INTEGER, discount INTEGER, example INTEGER DEFAULT 0);
CREATE VIEW IF NOT EXISTS financial_details AS
 SELECT uid,month,json_extract(body,'$.salary') AS salary,json_extract(body,'$.rent') AS housing,
 json_extract(body,'$.bills') AS bills,json_extract(body,'$.debt') AS debt,
 json_extract(body,'$.family') AS family,coalesce(json_extract(body,'$.school'),0) AS school FROM plans;
CREATE VIEW IF NOT EXISTS psychological_tracking AS
 SELECT uid,id AS expense_id,date,mood,title AS activity FROM expenses WHERE mood IS NOT NULL;
CREATE TABLE IF NOT EXISTS ai_insights(
 uid INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE, analysis TEXT NOT NULL,
 updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, threshold INTEGER);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, action TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
"""


class Database:
    """Owns the SQL queries. Closing a request commits or rolls back all its writes."""

    def __init__(self, connection):
        self.connection = connection

    @classmethod
    @contextmanager
    def open(cls, path=DATABASE):
        with closing(sqlite3.connect(path, timeout=8)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield cls(connection)

    def begin_write(self):
        self.connection.execute("BEGIN IMMEDIATE")

    def commit(self):
        self.connection.commit()

    @classmethod
    def initialize(cls, path=DATABASE):
        path.parent.mkdir(parents=True, exist_ok=True)
        with cls.open(path) as db:
            db.connection.executescript(SCHEMA)
            db.begin_write()
            db._migrate()
            db._seed_offers()

    def _migrate(self):
        db = self.connection
        columns = {r["name"] for r in db.execute("PRAGMA table_info(users)")}
        if "is_active" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
            if "disabled" in columns:
                # Preserve suspended accounts when converting the old inverse flag.
                db.execute("UPDATE users SET is_active=0 WHERE disabled<>0")
                db.execute("ALTER TABLE users DROP COLUMN disabled")
        db.execute("INSERT OR IGNORE INTO ai_insights(uid,analysis) SELECT id,analysis FROM users WHERE analysis IS NOT NULL")
        db.execute("UPDATE users SET analysis=NULL WHERE analysis IS NOT NULL")
        if "occasion_id" not in {r["name"] for r in db.execute("PRAGMA table_info(offers)")}:
            db.execute("ALTER TABLE offers ADD COLUMN occasion_id INTEGER REFERENCES occasions")
            for row in db.execute("SELECT * FROM offers").fetchall():
                key = self._occasion_id(row["occasion"], row["start"], row["end"])
                db.execute("UPDATE offers SET occasion_id=? WHERE id=?", (key, row["id"]))
            for col in ("occasion", "start", "end"):
                db.execute(f"ALTER TABLE offers DROP COLUMN {col}")

    def _seed_offers(self):
        db = self.connection
        if db.execute("INSERT OR IGNORE INTO settings VALUES(1,80)").rowcount:
            for offer in CATALOG:
                key = self._occasion_id(offer.occasion, offer.start.isoformat(), offer.end.isoformat())
                db.execute("INSERT INTO offers(occasion_id,title,code,price,discount,example) VALUES(?,?,?,?,?,1)",
                           (key, offer.item, offer.code, offer.price * 100, offer.discount))
        # Add illustrative campaigns once, preserving later edits by an administrator.
        today = riyadh_today()
        if db.execute("PRAGMA user_version").fetchone()[0] >= 1:
            return
        db.execute("PRAGMA user_version=1")
        key = self._occasion_id("عروض الشهر", today.replace(day=1).isoformat(),
                          ((today.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)).isoformat())
        db.executemany("INSERT OR IGNORE INTO offers(occasion_id,title,code,price,discount,example) VALUES(?,?,?,?,?,1)",
                       [(key,"سلة المواد الغذائية","DEMO-SAVE10",8000,10),
                        (key,"مستلزمات الدراسة","DEMO-STUDY15",15000,15),
                        (key,"سماعات لاسلكية","DEMO-AUDIO20",32000,20)])
        for name, title, code, price, discount, m, d in (
            ("يوم التأسيس", "مستلزمات المنزل", "DEMO-HOME15", 12000, 15, 2, 22),
            ("اليوم الوطني", "السلة الغذائية", "DEMO-KSA10", 5000, 10, 9, 23),
        ):
            event = date(today.year, m, d)
            if event + timedelta(days=3) < today:
                event = event.replace(year=today.year + 1)
            key = self._occasion_id(name, (event-timedelta(days=3)).isoformat(), (event+timedelta(days=3)).isoformat())
            db.execute("INSERT OR IGNORE INTO offers(occasion_id,title,code,price,discount,example) VALUES(?,?,?,?,?,1)",
                       (key, title, code+'-'+str(event.year), price, discount))

    def _occasion_id(self, name, start, end):
        fields = (name, start, end)
        self.connection.execute("INSERT OR IGNORE INTO occasions(name,start,end) VALUES(?,?,?)", fields)
        return self.connection.execute("SELECT id FROM occasions WHERE name=? AND start=? AND end=?", fields).fetchone()[0]

    # Accounts and sign-in sessions
    def user_by_email(self, email):
        return self.connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()

    def register(self, email, name, salt, verifier):
        try:
            return self.connection.execute(
                "INSERT INTO users(email,name,salt,verifier) VALUES(?,?,?,?)",
                (email, name, salt, verifier)).lastrowid
        except sqlite3.IntegrityError:
            raise ValueError("البريد مسجل مسبقا. اختر تسجيل الدخول.") from None

    def expire_sessions(self, now):
        self.connection.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        self.connection.execute("DELETE FROM users WHERE demo_until<=?", (now,))

    def start_session(self, uid, old_token_hash, new_token_hash, expires):
        self.connection.execute("DELETE FROM sessions WHERE token=?", (old_token_hash,))
        self.connection.execute("INSERT INTO sessions VALUES(?,?,?)", (new_token_hash, uid, expires))

    def session_user(self, token_hash):
        return self.connection.execute("""
            SELECT u.*,a.analysis AS insight FROM users u JOIN sessions s ON u.id=s.uid
            LEFT JOIN ai_insights a ON a.uid=u.id WHERE token=? AND expires>? AND u.is_active=1
        """, (token_hash, time.time())).fetchone()

    def end_session(self, token_hash, user):
        self.connection.execute("DELETE FROM sessions WHERE token=?", (token_hash,))
        if user["demo_until"]:
            self.connection.execute("DELETE FROM users WHERE id=?", (user["id"],))

    def create_demo(self, analysis, expires):
        db = self.connection
        name = "سارة" if analysis else "نورة"
        uid = db.execute("INSERT INTO users(name,demo_until) VALUES(?,?)", (name, expires)).lastrowid
        today = riyadh_today()
        month = today.isoformat()[:7]
        plan = dict(salary=1000000 if analysis else 550000, rent=220000, bills=38000, debt=62000, family=20000, school=10000)
        previous = today.replace(day=1)-timedelta(days=1)
        for period in (previous.isoformat()[:7], month):
            db.execute("INSERT INTO plans VALUES(?,?,?)", (uid, period, json.dumps(plan)))
        db.execute("UPDATE users SET profile=? WHERE id=?",
                   (json.dumps(dict(marital="متزوج", dependents=1, tracking=bool(analysis))), uid))
        if analysis:
            db.execute("INSERT INTO ai_insights(uid,analysis) VALUES(?,?)", (uid, json.dumps(analysis)))
        samples = [
            ("قهوة الصباح", "طعام", 22, "سعيد"), ("تعبئة وقود", "نقل", 135, "متوتر"),
            ("مشتريات المنزل", "تسوق", 349, "سعيد"), ("اشتراك النادي", "صحة", 220, "سعيد"),
            ("وجبة غداء", "طعام", 86, "ملل"), ("مستلزمات الدراسة", "تعليم", 180, "متوتر"),
            ("سوبر ماركت", "طعام", 410, "سعيد"), ("رحلة بالسيارة", "نقل", 48, "حزين"),
            ("تذاكر سينما", "ترفيه", 100, "ملل"), ("متجر الملابس", "تسوق", 260, "ملل"),
        ]
        for i, (title, category, price, mood) in enumerate(samples):
            stamp = today - timedelta(days=min(i, today.day - 1))
            db.execute("INSERT INTO expenses(uid,date,category,amount,title,mood) VALUES(?,?,?,?,?,?)",
                       (uid, stamp.isoformat(), category, price * 100, title, mood if analysis else None))
            if i < 8:
                db.execute("INSERT INTO expenses(uid,date,category,amount,title,mood) VALUES(?,?,?,?,?,?)",
                           (uid, (previous-timedelta(days=i*3)).isoformat(), category, price * 95, title, mood if analysis else None))
        return uid

    # Financial profiles, saved analyses and individual expenses
    def save_profile(self, uid, month, profile, plan, analysis):
        db = self.connection
        db.execute("INSERT OR REPLACE INTO plans VALUES(?,?,?)", (uid, month, json.dumps(plan)))
        db.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(profile), uid))
        if analysis:
            db.execute("INSERT OR REPLACE INTO ai_insights(uid,analysis) VALUES(?,?)", (uid, json.dumps(analysis)))
        else:
            db.execute("DELETE FROM ai_insights WHERE uid=?", (uid,))
            db.execute("UPDATE expenses SET mood=NULL WHERE uid=? AND mood IS NOT NULL", (uid,))
        self.record("تحديث الملف المالي")

    def plan_for(self, uid, month):
        # A plan applies until the user saves a newer one.
        row = self.connection.execute(
            "SELECT body FROM plans WHERE uid=? AND month<=? ORDER BY month DESC LIMIT 1",
            (uid, month)).fetchone()
        return json.loads(row[0]) if row else {}

    def update_insights(self, uid, analysis):
        self.connection.execute("UPDATE ai_insights SET analysis=?, updated=CURRENT_TIMESTAMP WHERE uid=?",
                                (json.dumps(analysis), uid))

    def monthly_expenses(self, uid, month):
        rows = self.connection.execute("""
            SELECT id,date,category,title,amount,mood FROM expenses
            WHERE uid=? AND date BETWEEN ? AND ? ORDER BY date DESC,id DESC
        """, (uid, month + "-01", month + "-31"))
        return [dict(row) for row in rows]

    def add_expense(self, uid, item, reference):
        return self.connection.execute("""
            INSERT OR IGNORE INTO expenses(uid,date,category,amount,title,mood,reference)
            VALUES(?,?,?,?,?,?,?)
        """, (uid, item.date, item.category, item.amount, item.title, item.mood, reference)).rowcount

    def set_mood(self, uid, expense_id, mood):
        return self.connection.execute("UPDATE expenses SET mood=? WHERE uid=? AND id=?",
                                       (mood, uid, expense_id)).rowcount

    def remove_expense(self, uid, expense_id):
        if self.connection.execute("DELETE FROM expenses WHERE uid=? AND id=?", (uid, expense_id)).rowcount:
            self.record("حذف مصروف")

    # Offers and administration
    def offers(self):
        rows = self.connection.execute("""
            SELECT o.*,c.name AS occasion,c.start,c.end FROM offers o
            JOIN occasions c ON o.occasion_id=c.id ORDER BY c.start DESC
        """)
        return [dict(row) for row in rows]

    def save_offer(self, name, start, end, title, code, price, discount, offer_id=None):
        # The admin write transaction keeps the code check and the save together.
        duplicate = self.connection.execute(
            "SELECT 1 FROM offers WHERE code=? COLLATE NOCASE AND id IS NOT ?", (code, offer_id))
        if duplicate.fetchone():
            raise ValueError("رمز الخصم مستخدم في عرض آخر. اختر رمزًا مختلفًا.")
        key = self._occasion_id(name, start, end)
        values = (key, title, code, price, discount)
        if offer_id is None:
            self.connection.execute(
                "INSERT INTO offers(occasion_id,title,code,price,discount) VALUES(?,?,?,?,?)", values)
        else:
            result = self.connection.execute("""
                UPDATE offers SET occasion_id=?, title=?, code=?, price=?, discount=? WHERE id=?
            """, (*values, offer_id))
            if not result.rowcount:
                raise ValueError("هذا العرض لم يعد موجودًا. حدّث قائمة العروض.")

    def remove_offer(self, offer_id):
        offer = self.connection.execute("SELECT title FROM offers WHERE id=?", (offer_id,)).fetchone()
        if not offer:
            raise ValueError("هذا العرض لم يعد موجودًا. حدّث قائمة العروض.")
        self.connection.execute("DELETE FROM offers WHERE id=?", (offer_id,))
        return offer["title"]

    def threshold(self):
        return self.connection.execute("SELECT threshold FROM settings WHERE id=1").fetchone()[0]

    def set_threshold(self, value):
        self.connection.execute("UPDATE settings SET threshold=? WHERE id=1", (value,))

    def discussion_admin(self):
        # This reserved identifier is not an email and cannot be registered publicly.
        self.connection.execute(
            "INSERT INTO users(email,name,admin) VALUES('admin','إدارة رفد',1) ON CONFLICT(email) DO NOTHING")
        user = self.user_by_email("admin")
        if not user["admin"]:
            raise ValueError("حساب الإدارة غير مفعّل.")
        return user["id"]

    def grant_admin(self, email):
        return self.connection.execute("UPDATE users SET admin=1 WHERE email=?", (email,)).rowcount

    def count_accounts(self):
        return self.connection.execute("SELECT COUNT(*) FROM users WHERE demo_until IS NULL AND COALESCE(admin, 0)=0").fetchone()[0]

    def account_page(self, query, page):
        # SQLite instr treats % and _ as literal characters in names and addresses.
        where = """FROM users WHERE demo_until IS NULL AND COALESCE(admin,0)=0
                   AND (instr(lower(email),lower(?)) OR instr(lower(name),lower(?)))"""
        args = (query, query)
        total = self.connection.execute("SELECT COUNT(*) " + where, args).fetchone()[0]
        pages = max(1, (total + 9) // 10)
        page = min(page, pages)
        rows = self.connection.execute(
            "SELECT id,name,email,is_active " + where + " ORDER BY id DESC LIMIT 10 OFFSET ?",
            (*args, (page - 1) * 10))
        users = [dict(row, is_active=bool(row["is_active"])) for row in rows]
        return dict(users=users, page=page, total=total, pages=pages)

    def change_account(self, actor, uid, email, task):
        # Match both fields because SQLite can reuse a deleted row's id.
        target = "id=? AND email=? AND id<>? AND demo_until IS NULL AND COALESCE(admin,0)=0"
        args = (uid, email, actor)
        db = self.connection
        if task == "deleteAccount":
            changed = db.execute("DELETE FROM users WHERE " + target, args).rowcount
            event = "حذف حساب مستخدم"
        elif task in ("disable", "enable"):
            is_active = int(task == "enable")
            changed = db.execute("UPDATE users SET is_active=? WHERE " + target + " AND is_active<>?",
                                 (is_active, *args, is_active)).rowcount
            if changed and not is_active:
                db.execute("DELETE FROM sessions WHERE uid=?", (uid,))
            event = "إعادة تفعيل حساب مستخدم" if is_active else "إيقاف حساب مستخدم"
        else:
            raise ValueError("اختر إجراء صالحا.")
        if not changed:
            raise ValueError("تغيّرت بيانات الحساب أو حالته. حدّث قائمة المستخدمين.")
        self.record(event)
        return "تم " + event + "."

    def record(self, event):
        self.connection.execute("INSERT INTO audit(action) VALUES(?)", (event,))

    def activity_page(self, before=None):
        # A new event cannot push an older event onto two pages.
        query = "SELECT id, action, stamp FROM audit"
        if before is not None:
            query += " WHERE id < ?"
        rows = self.connection.execute(query + " ORDER BY id DESC LIMIT 13",
                                       (before,) if before is not None else ()).fetchall()
        return dict(audit=[dict(row) for row in rows[:12]], hasMore=len(rows) > 12)

    def table_counts(self):
        # One SQLite snapshot. Only counts and the fixed table names leave this function.
        counts = self.connection.execute("""
            SELECT (SELECT COUNT(*) FROM users) AS users,
                   (SELECT COUNT(*) FROM sessions) AS sessions,
                   (SELECT COUNT(*) FROM plans) AS plans,
                   (SELECT COUNT(*) FROM expenses) AS expenses,
                   (SELECT COUNT(*) FROM ai_insights) AS ai_insights,
                   (SELECT COUNT(*) FROM occasions) AS occasions,
                   (SELECT COUNT(*) FROM offers) AS offers,
                   (SELECT COUNT(*) FROM settings) AS settings,
                   (SELECT COUNT(*) FROM audit) AS audit
        """).fetchone()
        return [{"name": name, "count": counts[name]} for name in counts.keys()]
