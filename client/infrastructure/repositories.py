"""Infrastructure: реализации репозиториев поверх локального сервиса (SAD 5.2: *RepositoryImpl)."""
from ..domain import repositories as repo
from ..domain.entities import Ad, Chat, Job, JobReport, Message, Notification, Report, User
from ..domain.errors import AuthError


def _user(d):
    return User(d["id"], d["name"], d["role"], d["location"], d.get("notify", True), d.get("blocked", False))


def _ad(d):
    return Ad(d["id"], d["type"], d["title"], d["description"], d["category"], d["status"], d["location"],
              d["author_id"], d["author_name"], d["created"], d.get("my_chat_id"))


def _chat(d):
    return Chat(d["id"], d["ad_id"], d["ad_title"], d["partner_name"], d.get("last_text", ""))


def _message(d):
    return Message(d["id"], d["chat_id"], d["sender_id"], d["sender_name"], d["text"], d["created"])


def _job(d):
    return Job(d["id"], d["title"], d["description"], d["category"], d["status"], d["location"],
               d["workers_needed"], d["hours_each"], d["budget"], d["share"], d["author_id"], d["author_name"],
               d["created"], d["members"], d["joined"], d.get("my_role", ""))


def _group_chat(d):
    return Chat(d["id"], 0, d["title"], f"Команда проекта · {d['participants']} уч.", "", job_id=d["id"])


class UserRepositoryImpl(repo.UserRepository):
    def __init__(self, net, store):
        self.net, self.store = net, store

    def locations(self):
        return self.net.request("GET", "/locations", auth=False)["tree"]

    def _enter(self, data):
        self.net.configure(data["token"])
        self.store.save(data["token"])
        return _user(data["user"])

    def register(self, name, password, location):
        self.net.configure()
        return self._enter(self.net.request(
            "POST", "/register", {"name": name, "password": password, "location": location}))

    def login(self, name, password):
        self.net.configure()
        return self._enter(self.net.request("POST", "/login", {"name": name, "password": password}))

    def restore(self):
        token = self.store.load().get("token")
        if not token:
            return None
        self.net.configure(token)
        try:
            return _user(self.net.request("GET", "/me")["user"])
        except AuthError:
            self.store.clear_token()
            self.net.configure()
            return None

    def logout(self):
        try:
            self.net.request("POST", "/logout")
        except Exception:
            pass  # локальный выход выполняем в любом случае
        self.store.clear_token()
        self.net.configure()

    def update_profile(self, name, location, notify):
        return _user(self.net.request("PUT", "/me", {"name": name, "location": location, "notify": notify})["user"])


class AdRepositoryImpl(repo.AdRepository):
    def __init__(self, net):
        self.net = net

    def feed(self, flt):
        params = {"level": flt.level, "type": flt.type, "category": flt.category, "q": flt.query}
        return [_ad(a) for a in self.net.request("GET", "/ads", params={k: v for k, v in params.items() if v != ""})["ads"]]

    def get(self, ad_id):
        return _ad(self.net.request("GET", f"/ads/{ad_id}")["ad"])

    def create(self, ad_type, title, description, category):
        return _ad(self.net.request("POST", "/ads", {
            "type": ad_type, "title": title, "description": description, "category": category})["ad"])

    def set_status(self, ad_id, status):
        return _ad(self.net.request("POST", f"/ads/{ad_id}/status", {"status": status})["ad"])

    def mine(self, status):
        params = {"status": status} if status else None
        return [_ad(a) for a in self.net.request("GET", "/my/ads", params=params)["ads"]]

    def report(self, ad_id, reason):
        self.net.request("POST", f"/ads/{ad_id}/report", {"reason": reason})

    def respond(self, ad_id):
        return _chat(self.net.request("POST", f"/ads/{ad_id}/respond")["chat"])


class ChatRepositoryImpl(repo.ChatRepository):
    def __init__(self, net):
        self.net = net

    def chats(self):
        return [_chat(c) for c in self.net.request("GET", "/chats")["chats"]]

    def messages(self, chat_id, after, group=False):
        params = {"after": after} if after else None
        base = "/jobs" if group else "/chats"
        return [_message(m) for m in self.net.request("GET", f"{base}/{chat_id}/messages", params=params)["messages"]]

    def send(self, chat_id, text, group=False):
        base = "/jobs" if group else "/chats"
        return _message(self.net.request("POST", f"{base}/{chat_id}/messages", {"text": text})["message"])


class JobRepositoryImpl(repo.JobRepository):
    def __init__(self, net):
        self.net = net

    def feed(self, flt):
        params = {"level": flt.level, "category": flt.category, "q": flt.query, "mine": "1" if flt.mine else ""}
        return [_job(j) for j in self.net.request(
            "GET", "/jobs", params={k: v for k, v in params.items() if v != ""})["jobs"]]

    def get(self, job_id):
        return _job(self.net.request("GET", f"/jobs/{job_id}")["job"])

    def create(self, title, description, category, workers, hours, budget):
        return _job(self.net.request("POST", "/jobs", {
            "title": title, "description": description, "category": category,
            "workers_needed": workers, "hours_each": hours, "budget": budget})["job"])

    def join(self, job_id):
        return _job(self.net.request("POST", f"/jobs/{job_id}/join")["job"])

    def leave(self, job_id):
        return _job(self.net.request("POST", f"/jobs/{job_id}/leave")["job"])

    def set_status(self, job_id, status):
        return _job(self.net.request("POST", f"/jobs/{job_id}/status", {"status": status})["job"])

    def report(self, job_id, reason):
        self.net.request("POST", f"/jobs/{job_id}/report", {"reason": reason})

    def group_chat(self, job_id):
        return _group_chat(self.net.request("GET", f"/jobs/{job_id}/chat")["chat"])


class ModerationRepositoryImpl(repo.ModerationRepository):
    def __init__(self, net):
        self.net = net

    def reports(self):
        out = []
        for r in self.net.request("GET", "/reports")["reports"]:
            a = r["ad"]
            out.append(Report(r["id"], r["reason"], r["created"], r["reporter_name"], a["id"], a["title"],
                              a["description"], a["author_id"], a["author_name"], a["author_blocked"]))
        return out

    def resolve(self, report_id, action):
        self.net.request("POST", f"/reports/{report_id}/resolve", {"action": action})

    def block(self, user_id, blocked):
        self.net.request("POST", f"/users/{user_id}/block", {"blocked": blocked})

    def job_reports(self):
        return [JobReport(r["id"], r["reason"], r["created"], r["reporter_name"], r["job_id"], r["title"],
                          r["description"], r["budget"], r["author_id"], r["author_name"], r["author_blocked"])
                for r in self.net.request("GET", "/job-reports")["reports"]]

    def resolve_job_report(self, report_id, action):
        self.net.request("POST", f"/job-reports/{report_id}/resolve", {"action": action})


class NotificationRepositoryImpl(repo.NotificationRepository):
    """Push-замена для MVP: клиент опрашивает сервер (PushService из SAD требует FCM/APNs)."""

    def __init__(self, net):
        self.net = net

    def poll(self):
        return [Notification(n["id"], n["kind"], n["text"], n.get("ref_id"))
                for n in self.net.request("POST", "/notifications/poll")["notifications"]]
