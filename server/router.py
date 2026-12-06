"""Маршрутизация API без сетевых зависимостей: используется и локальным клиентом (без сервера),
и HTTP-обёрткой http_api."""
import re

from . import locations
from .services import (AD_TYPES, CATEGORIES, JOB_CATEGORIES, JOB_REPORT_REASONS, REPORT_REASONS, ApiError, public_user)

# (метод, шаблон, нужна ли авторизация, обработчик(service, user, p, q, b))
ROUTES = [
    ("GET", r"/api/health", False, lambda s, u, p, q, b: {"ok": True}),
    ("GET", r"/api/locations", False, lambda s, u, p, q, b: {"tree": locations.TREE}),
    ("GET", r"/api/meta", False, lambda s, u, p, q, b: {
        "categories": CATEGORIES, "types": list(AD_TYPES), "report_reasons": REPORT_REASONS,
        "job_categories": JOB_CATEGORIES, "job_report_reasons": JOB_REPORT_REASONS}),
    ("POST", r"/api/register", False, lambda s, u, p, q, b: s.register(b.get("name"), b.get("password"), b.get("location"))),
    ("POST", r"/api/login", False, lambda s, u, p, q, b: s.login(b.get("name"), b.get("password"))),
    ("GET", r"/api/me", True, lambda s, u, p, q, b: {"user": public_user(u)}),
    ("PUT", r"/api/me", True, lambda s, u, p, q, b: {"user": s.update_profile(u, b)}),
    ("GET", r"/api/ads", True, lambda s, u, p, q, b: {"ads": s.feed(u, q)}),
    ("POST", r"/api/ads", True, lambda s, u, p, q, b: {"ad": s.create_ad(u, b)}),
    ("GET", r"/api/my/ads", True, lambda s, u, p, q, b: {"ads": s.my_ads(u, q.get("status"))}),
    ("GET", r"/api/ads/(\d+)", True, lambda s, u, p, q, b: {"ad": s.get_ad(u, int(p[0]))}),
    ("POST", r"/api/ads/(\d+)/status", True, lambda s, u, p, q, b: {"ad": s.set_status(u, int(p[0]), b.get("status"))}),
    ("POST", r"/api/ads/(\d+)/respond", True, lambda s, u, p, q, b: {"chat": s.respond(u, int(p[0]))}),
    ("POST", r"/api/ads/(\d+)/report", True, lambda s, u, p, q, b: s.report(u, int(p[0]), b.get("reason"))),
    ("GET", r"/api/chats", True, lambda s, u, p, q, b: {"chats": s.chats(u)}),
    ("GET", r"/api/chats/(\d+)/messages", True, lambda s, u, p, q, b: {"messages": s.messages(u, int(p[0]), q.get("after"))}),
    ("POST", r"/api/chats/(\d+)/messages", True, lambda s, u, p, q, b: {"message": s.send_message(u, int(p[0]), b.get("text"))}),
    ("POST", r"/api/notifications/poll", True, lambda s, u, p, q, b: {"notifications": s.poll_notifications(u)}),
    ("GET", r"/api/jobs", True, lambda s, u, p, q, b: {"jobs": s.job_feed(u, q)}),
    ("POST", r"/api/jobs", True, lambda s, u, p, q, b: {"job": s.create_job(u, b)}),
    ("GET", r"/api/jobs/chats", True, lambda s, u, p, q, b: {"chats": s.my_job_chats(u)}),
    ("GET", r"/api/jobs/(\d+)", True, lambda s, u, p, q, b: {"job": s.get_job(u, int(p[0]))}),
    ("POST", r"/api/jobs/(\d+)/join", True, lambda s, u, p, q, b: {"job": s.join_job(u, int(p[0]))}),
    ("POST", r"/api/jobs/(\d+)/leave", True, lambda s, u, p, q, b: {"job": s.leave_job(u, int(p[0]))}),
    ("POST", r"/api/jobs/(\d+)/status", True, lambda s, u, p, q, b: {"job": s.set_job_status(u, int(p[0]), b.get("status"))}),
    ("POST", r"/api/jobs/(\d+)/report", True, lambda s, u, p, q, b: s.report_job(u, int(p[0]), b.get("reason"))),
    ("GET", r"/api/jobs/(\d+)/chat", True, lambda s, u, p, q, b: {"chat": s.job_chat_info(u, int(p[0]))}),
    ("GET", r"/api/jobs/(\d+)/messages", True, lambda s, u, p, q, b: {"messages": s.job_messages(u, int(p[0]), q.get("after"))}),
    ("POST", r"/api/jobs/(\d+)/messages", True, lambda s, u, p, q, b: {"message": s.send_job_message(u, int(p[0]), b.get("text"))}),
    ("GET", r"/api/job-reports", True, lambda s, u, p, q, b: {"reports": s.job_reports(u)}),
    ("POST", r"/api/job-reports/(\d+)/resolve", True, lambda s, u, p, q, b: s.resolve_job_report(u, int(p[0]), b.get("action"))),
    ("POST", r"/api/logout", True, None),  # обрабатывается отдельно (нужен токен)
    ("GET", r"/api/reports", True, lambda s, u, p, q, b: {"reports": s.reports(u)}),
    ("POST", r"/api/reports/(\d+)/resolve", True, lambda s, u, p, q, b: s.resolve_report(u, int(p[0]), b.get("action"))),
    ("POST", r"/api/users/(\d+)/block", True, lambda s, u, p, q, b: s.block_user(u, int(p[0]), bool(b.get("blocked", True)))),
]
_COMPILED = [(m, re.compile("^" + pat + "$"), auth, fn) for m, pat, auth, fn in ROUTES]


def dispatch(service, method, path, query, body, token):
    """Маршрутизация запроса к сервису; используется и HTTP-сервером, и локальным клиентом."""
    path_known = False
    for m, rx, auth, fn in _COMPILED:
        match = rx.match(path)
        if not match:
            continue
        path_known = True
        if m != method:
            continue
        user = service.authenticate(token) if auth else None
        if path == "/api/logout":
            return service.logout(token)
        return fn(service, user, match.groups(), query, body)
    raise ApiError(405 if path_known else 404, "Метод не поддерживается" if path_known else "Не найдено")
