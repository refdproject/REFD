"""Serve the REFD client through a Streamlit component, with one cookie jar per session."""
import asyncio
from base64 import b64decode
from importlib import reload
import re
import secrets
from threading import Lock, Thread

from cachetools import TTLCache
import requests
import streamlit as st
import streamlit.components.v1 as components
from tornado import web
from tornado.httpserver import HTTPServer
from tornado.netutil import bind_sockets

import mobile


@st.cache_resource
def demo_sessions():
    """Keep the demo cookie on the server across a Streamlit websocket restart."""
    return TTLCache(maxsize=4096, ttl=12 * 3600), Lock()


def resume_demo(client, ticket):
    if not isinstance(ticket, str) or not re.fullmatch(r"[\w-]{43}", ticket):
        return
    key = mobile.digest(ticket)
    registry, lock = demo_sessions()
    with lock:
        cookie = registry.get(key)
    if cookie:
        client.cookies.set("refd_session", cookie, domain="127.0.0.1", path="/")
        st.session_state.refd_demo_key = key


def forget_demo():
    key = st.session_state.pop("refd_demo_key", None)
    if key:
        registry, lock = demo_sessions()
        with lock:
            registry.pop(key, None)


@st.cache_resource
def service(api_revision):
    # Start a new handler after a deployment changes the accepted profile fields.
    reload(mobile)
    mobile.initialize()
    sockets = bind_sockets(0, address="127.0.0.1")
    port = sockets[0].getsockname()[1]

    async def listen():
        server = HTTPServer(web.Application([(r"/api/([a-z]+)", mobile.API)]), max_body_size=2_200_000)
        server.add_sockets(sockets)
        await asyncio.Event().wait()

    Thread(target=asyncio.run, args=(listen(),), daemon=True).start()
    return f"http://127.0.0.1:{port}/api/"


def handle(command):
    route, data = command["action"], command.get("body")
    admin_view = st.query_params.get("view") == "admin"
    if admin_view:
        if route == "adminlogin":
            # Only the server adds the private invitation. It never goes into component props.
            data = {"username": data["username"], "password": data["password"],
                    "invite": st.session_state.get("refd_invite", "")}
        elif route not in ("admin", "logout") and not route.startswith("state?"):
            raise ValueError()
    elif route == "adminlogin":
        raise ValueError()
    if "refd_session" not in st.session_state:
        client = requests.Session()
        client.trust_env = False
        client.headers["X-REFD"] = "1"
        if not admin_view and route.startswith("state?"):
            resume_demo(client, command.get("demoTicket"))
        st.session_state.refd_session = client
    client = st.session_state.refd_session
    base = service((mobile.ROOT / "mobile.py").stat().st_mtime_ns)
    if re.fullmatch(r"state\?month=(?:[0-9]{4}-[0-9]{2})?|monthly\?month=[0-9]{4}-[0-9]{2}&format=json", route):
        response = client.get(base + route, timeout=30)
    elif route == "preview":
        if len(data["b64"]) > 2_700_000:
            raise ValueError()
        upload = (data["name"], b64decode(data["b64"], validate=True))
        response = client.post(base + route, files={"file": upload}, timeout=20)
    elif route in ("adminlogin", "login", "register", "demo", "logout", "profile", "recommend", "expenses", "remove", "admin", "mood"):
        response = client.post(base + route, json=data, timeout=40)
    else:
        raise ValueError()
    result = {**response.json(), "status": response.status_code}
    if admin_view and route.startswith("state?"):
        result["adminPortal"] = True
    if admin_view and response.ok and route in ("adminlogin", "logout"):
        st.session_state.pop("refd_invite", None)
    if response.ok and route in ("demo", "login", "register", "logout"):
        forget_demo()
        if route == "demo":
            # Only a successful demo sign-in can create a temporary ticket.
            ticket = secrets.token_urlsafe(32)
            key = mobile.digest(ticket)
            registry, lock = demo_sessions()
            with lock:
                registry[key] = client.cookies["refd_session"]
            st.session_state.refd_demo_key = key
            result["demoTicket"] = ticket
    elif response.status_code == 401 or result.get("signedIn") is False:
        forget_demo()
    return result


@st.dialog("تقرير رفد المالي الشهري")
def report_dialog(month, pdf):
    st.download_button(f"تنزيل ملف PDF لشهر {month}", data=pdf, mime="application/pdf",
                       file_name=f"REFD-{month}.pdf", on_click="ignore", width="stretch")


def show():
    st.set_page_config(page_title="رفد | إدارة المصروفات", page_icon=str(mobile.ROOT/"refd-mark.png"),
                       layout="wide", initial_sidebar_state="collapsed")
    st.markdown("""<style>
    header[data-testid=stHeader],#MainMenu,footer,.stAppDeployButton,[data-testid=stToolbar],
    [data-testid=stDecoration],[data-testid=stStatusWidget]{display:none!important}
    .stMainBlockContainer{max-width:100%!important;padding:0!important}
    [data-testid=stVerticalBlock]{gap:0!important}
    [data-testid=stElementContainer]:has(> .stMarkdown){display:none}
    [data-testid=stDialog] [data-testid=stDownloadButton] button {
        background:#075543;color:white;border:0;border-radius:12px;min-height:46px
    }
    iframe[title*="refd_web"]{display:block!important;height:100dvh!important;width:100%!important;border:0}
    .stMain{overflow:hidden}
    </style>""", unsafe_allow_html=True)
    if not st.context.is_embedded:
        # The Community Cloud toolbar floats over the bottom right of a phone.
        st.markdown("""<style>
        @media(max-width:920px){
            iframe[title*="refd_web"]{height:calc(100dvh - 52px)!important}
        }
        </style>""", unsafe_allow_html=True)
    if st.query_params.get("view") == "admin" and "invite" in st.query_params:
        invitation = st.query_params["invite"]
        if re.fullmatch(r"[A-Za-z0-9_-]{43}", invitation):
            st.session_state.refd_invite = invitation
        del st.query_params["invite"]
    client = components.declare_component("refd_web", path=str(mobile.ROOT / "web"))
    last = st.session_state.get("refd_reply", {})
    command = client(reply=last, key="refd_web", default=None)
    report = st.session_state.pop("refd_monthly_pdf", None)
    if isinstance(command, dict) and command.get("id") and command["id"] != last.get("id"):
        try:
            result = handle(command)
            if "pdf" in result and command["action"].startswith("monthly?"):
                month = command["action"].split("=", 1)[1][:7]
                # Let Streamlit serve the file as an attachment outside the nested iframe.
                st.session_state.refd_monthly_pdf = (month, b64decode(result.pop("pdf"), validate=True))
                result["ready"] = True
        except (KeyError, TypeError, ValueError, requests.RequestException):
            result = {"error": "تعذر إتمام الطلب. راجع البيانات وحاول مرة أخرى."}
        st.session_state.refd_reply = {"id": command["id"], "result": result}
        st.rerun()
    if report:
        report_dialog(*report)
