"""Generate the three Arabic recommendations, with live and offline support."""
import ctypes
from ctypes import wintypes
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEFAULT_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'REFD-Local'
FILENAME = 'openrouter.dpapi'
TEAM_DEFAULT = Path(__file__).resolve().with_name('team.openrouter')


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]


def crypt(data, *, decrypt=False):
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    dest = Blob()
    operation = (ctypes.windll.crypt32.CryptUnprotectData if decrypt
                 else ctypes.windll.crypt32.CryptProtectData)
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise OSError('Windows could not access the REFD credential.')
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def read_key(directory):
    if sys.platform == 'win32':
        try:
            return crypt((directory / FILENAME).read_bytes(), decrypt=True).decode('ascii')
        except (OSError, ValueError):
            pass
    if key := os.environ.get('OPENROUTER_API_KEY', '').strip():
        return key
    try:
        return TEAM_DEFAULT.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        return ''


def save_key(directory, key):
    if not re.fullmatch(r'sk-or-[A-Za-z0-9_-]{20,500}', key):
        raise ValueError('Please enter a complete OpenRouter API key.')
    sealed = crypt(key.encode('ascii'))
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        temp.write(sealed)
    try:
        os.replace(temp.name, directory / FILENAME)
    finally:
        Path(temp.name).unlink(missing_ok=True)


MODEL = 'nvidia/nemotron-3-ultra-550b-a55b:free'
EDITION = 'formal-arabic-v2'
MENU_PATH = Path(__file__).resolve().parent / 'models' / 'recommendation_menu.json'
URL = 'https://openrouter.ai/api/v1/chat/completions'
BUDGETS = ('no_budget', 'budget_inconsistent', 'budget_followed')


class AdviceError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def tip(value):
    if not isinstance(value, str):
        raise AdviceError('format')
    value = value.strip()
    if (not 8 <= len(value) <= 280 or len(re.findall(r'[\u0621-\u064a]', value)) < 6
            or re.search(r'[\d<>{}\x00-\x1f]|https?://', value)):
        raise AdviceError('format')
    return value


def completion(key, prompt, *, opener=None):
    if not isinstance(key, str) or not key.strip() or len(key) > 512 or not re.fullmatch(r'[\x21-\x7e]+', key.strip()):
        raise AdviceError('key')
    payload = dict(model=MODEL, messages=[{'role':'user','content':prompt}],
                   temperature=0.35, max_tokens=1100, reasoning={'effort':'none','exclude':True},
                   provider={'sort':'latency'})
    req = Request(URL, data=json.dumps(payload).encode(), method='POST',
                  headers={'Content-Type':'application/json','Authorization':'Bearer '+key.strip()})
    try:
        client = opener if opener is not None else build_opener(NoRedirect())
        with client.open(req, timeout=75) as response:
            raw = response.read(100001)
        if len(raw) > 100000:
            raise AdviceError('format')
        reply = json.loads(raw)
        if isinstance(reply, dict) and isinstance(reply.get('error'), dict):
            raise AdviceError(provider_reason(reply['error'].get('code')))
        if not isinstance(reply, dict) or reply.get('model') not in (MODEL, MODEL.removesuffix(':free')):
            raise AdviceError('provider')
        choice = reply['choices'][0]
        if choice.get('finish_reason') != 'stop':
            raise AdviceError('format')
        content = choice['message']['content'].strip().lstrip('\ufeff')
        if content.startswith(chr(96)*3):
            lines = content.splitlines()
            if lines[-1].strip() == chr(96)*3:
                content = '\n'.join(lines[1:-1])
        return json.loads(content)
    except HTTPError as exc:
        reason = provider_reason(exc.code)
        exc.close()
        raise AdviceError(reason) from None
    except TimeoutError:
        raise AdviceError('timeout') from None
    except (URLError, OSError, http.client.HTTPException):
        raise AdviceError('network') from None
    except (ValueError, KeyError, IndexError, AttributeError, TypeError):
        raise AdviceError('format') from None


def provider_reason(status):
    return {401:'key', 402:'credits', 403:'denied', 408:'timeout', 429:'rate',
            502:'busy', 503:'busy', 504:'timeout'}.get(status, 'provider')


def arabic_text(text):
    return ''.join(char for char in unicodedata.normalize('NFKD', text)
                   if not unicodedata.combining(char) and char != 'ـ')


def checked_entry(raw, section, key):
    entries = raw.get(section) if isinstance(raw, dict) else None
    value = tip(entries.get(key) if isinstance(entries, dict) else None)
    words = arabic_text(value)
    dialect = r"(?<!\w)(?:[وف])?(?:عشان|وش|ايش|وين|فلوسك|حط|خلي|خل|بكرة|بكره|اللي|شوف|تبغى|تبي|راح|هذي|هال\w+)(?!\w)"
    if re.search(dialect, words):
        raise AdviceError('format')
    if any(word in words for word in ('مجموعه', 'مجموعة', 'مجموعتك', 'زملائ', 'اقران', 'رفاق', 'جماع', 'الاخرين')):
        raise AdviceError('format')
    personal = section == 'shopping' and key != 'never'
    if personal and 'مزاجك' not in words:
        raise AdviceError('format')
    if not personal and any(word in words for word in ('مزاج', 'مشاعر', 'نفسيت', 'عاطف', 'شعور')):
        raise AdviceError('format')
    return value


def check_menu(raw):
    schema = {'expenses': ('0', '1'), 'budget': BUDGETS,
              'shopping': ('never', 'occasional', 'frequent')}
    clean = {}
    for section, keys in schema.items():
        entries = raw.get(section) if isinstance(raw, dict) else None
        if not isinstance(entries, dict) or set(entries) != set(keys):
            raise AdviceError('format')
        clean[section] = {key: checked_entry(raw, section, key) for key in keys}
    if len({v for section in clean.values() for v in section.values()}) != 8:
        raise AdviceError('format')
    return clean


def packaged_menu():
    if MENU_PATH.exists():
        document = json.loads(MENU_PATH.read_text(encoding='utf-8'))
        if document['model'] != MODEL or document['edition'] != EDITION:
            raise ValueError('Incompatible REFD recommendation file')
        return check_menu(document['menu'])
    return None


class TimedOpener:
    def open(self, request, timeout):
        return build_opener(NoRedirect()).open(request, timeout=min(25, timeout))


def recommendations(result, answers, *, offline=False, live_only=False, opener=None, budget=None):
    unavailable = None
    if not offline:
        key = read_key(DEFAULT_DIR)
        try:
            if not key:
                raise AdviceError("missing_key")
            data = {"group":result["group"], "frequent_expense_difficulty":result["spending"],
                    "cluster_mood_level":result["mood_level"], "self_reported_answers":answers}
            guidance = ""
            if budget is not None:
                data["monthly_budget_sar"] = budget
                guidance = """Use the recorded monthly totals, in Saudi riyals. These are partial records.
When a largest_category exists, mention that Arabic category naturally in the expenses action.
Otherwise suggest tracking the first expense. Never assume an unrecorded purchase.
Tailor the budget action to the remaining amount after commitments and recorded expenses.
For zero or negative remaining, prioritize essentials and do not suggest saving a surplus.
Do not repeat amounts, assume missing facts or give investment advice.
"""
            shopping_rule = ("Do not mention mood, emotions or feelings in any field."
                             if answers["mood_influence"] == "never" else
                             'Start shopping with the exact words "إذا أثر مزاجك في قرار الشراء" and finish with one action.')
            prompt = """Write three distinct practical recommendations in clear Modern Standard Arabic (العربية الفصحى)
for one reader. Use formal written vocabulary and grammar throughout. Avoid regional and colloquial expressions.
Return only a JSON object with three string fields: expenses, budget, shopping.
Use the supplied binary spending prediction (1 = often/always difficulty; 0 = less frequent),
the behavioral cluster level and the person's answers. Keep the group and model predictions fixed.
Advice should be one short action per field. The cluster is a group tendency, not a diagnosis.
Never mention a group, peers, a prediction or model names.
Do not infer income, debt or a specific emotion. Use no digits, offers, product names, or URLs.
The expenses and budget fields must not discuss mood.
""" + guidance + shopping_rule + """
Use exactly this structure, replacing each ellipsis with a short Arabic sentence:
{"expenses":"...","budget":"...","shopping":"..."}
Scenario:
""" + json.dumps(data, ensure_ascii=False)
            reply = completion(key,prompt,opener=opener or TimedOpener())
            if not isinstance(reply,dict) or set(reply)!={"expenses","budget","shopping"}:
                raise AdviceError("format")
            mood_key = "never" if answers["mood_influence"]=="never" else "occasional"
            tips = [checked_entry({k:{v:reply[k]}},k,v) for k,v in
                    [("expenses",str(result["spending"])),("budget",answers["budgeting_habit"]),
                     ("shopping",mood_key)]]
            if len(set(tips)) != 3:
                raise AdviceError("format")
            return {"model":MODEL, "source":"live_nemotron", "tips":tips}
        except AdviceError as error:
            if live_only:
                raise
            unavailable = error.reason
    menu = packaged_menu()
    if menu is None:
        raise ValueError("Missing verified Nemotron recommendation menu")
    mood_key = "never" if answers["mood_influence"]=="never" else (
        "never","occasional","frequent")[result["behavior"]]
    tips = [menu["expenses"][str(result["spending"])],menu["budget"][answers["budgeting_habit"]],
            menu["shopping"][mood_key]]
    return {"model":MODEL,"source":"packaged_nemotron","live_status":unavailable or "offline","tips":tips}


if __name__ == '__main__':
    if sys.platform != 'win32':
        sys.exit('Set OPENROUTER_API_KEY in the server environment on this system.')
    key = getpass.getpass('OpenRouter API key: ') if sys.stdin.isatty() else sys.stdin.readline()
    try:
        save_key(DEFAULT_DIR, key.strip())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print('REFD key saved for this Windows user.')
