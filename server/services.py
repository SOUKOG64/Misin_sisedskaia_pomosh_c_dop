"""Бизнес-логика сервера «Соседская помощь».

Правила из SAD (раздел 2, Business Rules):
  * объявления видят только жильцы той же локации (кампус/дом/подъезд/этаж);
  * в обычной ленте платные услуги запрещены; деньги допустимы только во вкладке «Услуги» и только
    для сложных групповых проектов (см. create_job: несколько исполнителей, минимальные объём и бюджет,
    стоп-слова бытовых просьб);
  * модерация обязательна (жалобы, удаление, блокировка).
"""
import hashlib
import hmac
import re
import secrets

from . import locations as loc

CATEGORIES = ["Ремонт", "Доставка", "Уборка", "Животные", "Другое"]
AD_TYPES = ("need", "offer")
REPORT_REASONS = ["Спам", "Платные услуги", "Оскорбления", "Другое"]
ROLE_USER, ROLE_MODERATOR = "user", "moderator"

# Признаки платных услуг: цена с валютой, «за плату», «платно» и т.п.
# («бесплатно» не срабатывает: перед «платно» нет границы слова)
PAID_RE = re.compile(
    r"(\d\s*(₽|р\b|руб|\$|€)|₽|\bза плату\b|\bза деньги\b|\bплатно\b|\bоплат[аыуе]\b)",
    re.IGNORECASE,
)


# ---- Платные групповые проекты («Услуги») ----------------------------------------------
JOB_CATEGORIES = ["Ремонт квартиры", "Переезд и перевозка мебели", "Уборка после ремонта",
                  "Благоустройство двора", "Монтаж и сборка", "Другое крупное"]
JOB_REPORT_REASONS = ["Простая работа за деньги", "Спам", "Оскорбления", "Другое"]
JOB_MIN_WORKERS, JOB_MAX_WORKERS = 2, 10     # проект требует команды: один человек не справится
JOB_MIN_HOURS_EACH = 2                       # минимум часов работы на каждого исполнителя
JOB_MIN_TOTAL_HOURS = 8                      # минимум человеко-часов на весь проект
JOB_MIN_BUDGET, JOB_MAX_BUDGET = 3000, 1_000_000
JOB_MIN_DESC = 40                            # описание объёма работ
JOB_OPEN, JOB_FULL, JOB_DONE, JOB_CANCELLED, JOB_REMOVED = "open", "in_progress", "done", "cancelled", "removed"

# Бытовые просьбы, за которые платить нельзя: их место в бесплатной ленте.
SIMPLE_RE = re.compile(
    r"\b(дрел\w*|одолж\w*|взаймы|покорм\w*|выгул\w*|донес\w*|донести|сумк\w*|лампочк\w*|гвозд\w*|"
    r"посылк\w*|батарейк\w*|продукт\w*|хлеб\w*|молок\w*|присмотр\w*|кот|кота|коту|кошк\w*|собак\w*|"
    r"полить|цветы|цветок|ключ\w*|зарядк\w*|соль|сахар)\b",
    re.IGNORECASE,
)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _text(value, field, lo, hi):
    if not isinstance(value, str):
        value = ""
    value = value.strip()
    if len(value) < lo:
        raise ApiError(400, f"Поле «{field}» не заполнено" if lo <= 1 else f"Поле «{field}»: минимум {lo} симв.")
    if len(value) > hi:
        raise ApiError(400, f"Поле «{field}»: максимум {hi} симв.")
    return value


def _hash(password, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 60_000).hex()


def public_user(u):
    return {
        "id": u["id"], "name": u["name"], "role": u["role"], "location": u["location"],
        "notify": bool(u["notify"]), "blocked": bool(u["blocked"]),
    }


class Service:
    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------------ users
    def ensure_moderator(self, name="moderator", password="moderator", location="Кампус Север/Дом 1"):
        if not self.db.one("SELECT id FROM users WHERE name_key=?", (name.lower(),)):
            self._insert_user(name, password, location, ROLE_MODERATOR)

    def _insert_user(self, name, password, location, role=ROLE_USER):
        salt = secrets.token_hex(16)
        uid = self.db.execute(
            "INSERT INTO users(name,name_key,salt,pass_hash,role,location) VALUES(?,?,?,?,?,?)",
            (name, name.lower(), salt, _hash(password, salt), role, location),
        )
        return self.db.one("SELECT * FROM users WHERE id=?", (uid,))

    def _new_session(self, user):
        token = secrets.token_hex(24)
        self.db.execute("INSERT INTO sessions(token,user_id) VALUES(?,?)", (token, user["id"]))
        return {"token": token, "user": public_user(user)}

    def register(self, name, password, location):
        name = _text(name, "Имя", 2, 30)
        if not isinstance(password, str) or len(password) < 4:
            raise ApiError(400, "Пароль: минимум 4 символа")
        if not loc.is_valid_path(location):
            raise ApiError(400, "Укажите локацию (минимум до дома)")
        if self.db.one("SELECT id FROM users WHERE name_key=?", (name.lower(),)):
            raise ApiError(409, "Это имя уже занято")
        return self._new_session(self._insert_user(name, password, location))

    def login(self, name, password):
        user = self.db.one("SELECT * FROM users WHERE name_key=?", (str(name or "").strip().lower(),))
        ok = user and hmac.compare_digest(_hash(str(password or ""), user["salt"]), user["pass_hash"])
        if not ok:
            raise ApiError(401, "Неверное имя или пароль")
        return self._new_session(user)

    def authenticate(self, token):
        row = self.db.one(
            "SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=?", (token,))
        if not row:
            raise ApiError(401, "Требуется вход")
        return row

    def logout(self, token):
        self.db.execute("DELETE FROM sessions WHERE token=?", (token,))
        return {"ok": True}

    def update_profile(self, user, data):
        name = _text(data.get("name", user["name"]), "Имя", 2, 30)
        location = data.get("location", user["location"])
        if not loc.is_valid_path(location):
            raise ApiError(400, "Укажите локацию (минимум до дома)")
        other = self.db.one("SELECT id FROM users WHERE name_key=? AND id<>?", (name.lower(), user["id"]))
        if other:
            raise ApiError(409, "Это имя уже занято")
        notify = 1 if data.get("notify", bool(user["notify"])) else 0
        self.db.execute("UPDATE users SET name=?, name_key=?, location=?, notify=? WHERE id=?",
                        (name, name.lower(), location, notify, user["id"]))
        return public_user(self.db.one("SELECT * FROM users WHERE id=?", (user["id"],)))

    # --------------------------------------------------------- notifications
    def _notify(self, user_id, kind, text, ref_id=None, force=False):
        target = self.db.one("SELECT notify FROM users WHERE id=?", (user_id,))
        if target and (force or target["notify"]):
            self.db.execute("INSERT INTO notifications(user_id,kind,text,ref_id) VALUES(?,?,?,?)",
                            (user_id, kind, text, ref_id))

    def poll_notifications(self, user):
        with self.db.lock:
            rows = self.db.query(
                "SELECT id,kind,text,ref_id FROM notifications WHERE user_id=? AND is_read=0 ORDER BY id",
                (user["id"],))
            if rows:
                self.db.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user["id"],))
        return rows

    # -------------------------------------------------------------------- ads
    def _ad_view(self, row, user):
        chat = self.db.one("SELECT id FROM chats WHERE ad_id=? AND helper_id=?", (row["id"], user["id"]))
        return {
            "id": row["id"], "type": row["type"], "title": row["title"], "description": row["description"],
            "category": row["category"], "status": row["status"], "location": row["location"],
            "author_id": row["author_id"], "author_name": row["author_name"], "created": row["created"],
            "my_chat_id": chat["id"] if chat else None,
        }

    _AD_SELECT = "SELECT ads.*, users.name AS author_name FROM ads JOIN users ON users.id=ads.author_id "

    def _get_ad_row(self, ad_id):
        row = self.db.one(self._AD_SELECT + "WHERE ads.id=?", (ad_id,))
        if not row:
            raise ApiError(404, "Объявление не найдено")
        return row

    def create_ad(self, user, data):
        if user["blocked"]:
            raise ApiError(403, "Вы заблокированы и не можете публиковать объявления")
        ad_type = data.get("type")
        if ad_type not in AD_TYPES:
            raise ApiError(400, "Неизвестный тип объявления")
        title = _text(data.get("title"), "Заголовок", 3, 80)
        description = _text(data.get("description"), "Описание", 1, 1000)
        category = data.get("category")
        if category not in CATEGORIES:
            raise ApiError(400, "Выберите категорию")
        if PAID_RE.search(title) or PAID_RE.search(description):
            raise ApiError(400, "Платные услуги в обычной ленте запрещены. Сложные командные работы — во вкладке «Услуги»")
        ad_id = self.db.execute(
            "INSERT INTO ads(author_id,type,title,description,category,location) VALUES(?,?,?,?,?,?)",
            (user["id"], ad_type, title, description, category, user["location"]))
        # UC-19: уведомить соседей по дому
        house = loc.prefix_for_level(user["location"], 2)
        label = "просит помощи" if ad_type == "need" else "предлагает помощь"
        for n in self.db.query("SELECT id, location FROM users WHERE id<>?", (user["id"],)):
            if loc.in_scope(n["location"], house):
                self._notify(n["id"], "new_ad", f"{user['name']} {label}: {title}", ad_id)
        return self._ad_view(self._get_ad_row(ad_id), user)

    def feed(self, user, params):
        try:
            level = int(params.get("level") or 2)
        except ValueError:
            raise ApiError(400, "Некорректный уровень локации")
        prefix = loc.prefix_for_level(user["location"], level)
        sql, args = self._AD_SELECT + "WHERE ads.status='open'", []
        if params.get("type"):
            sql += " AND ads.type=?"
            args.append(params["type"])
        if params.get("category"):
            sql += " AND ads.category=?"
            args.append(params["category"])
        rows = self.db.query(sql + " ORDER BY ads.id DESC LIMIT 500", args)
        q = (params.get("q") or "").strip().lower()
        result = []
        for r in rows:
            if not loc.in_scope(r["location"], prefix):
                continue
            if q and q not in r["title"].lower() and q not in r["description"].lower():
                continue
            result.append(self._ad_view(r, user))
        return result

    def get_ad(self, user, ad_id):
        row = self._get_ad_row(ad_id)
        is_mod = user["role"] == ROLE_MODERATOR
        participant = self.db.one("SELECT id FROM chats WHERE ad_id=? AND (author_id=? OR helper_id=?)",
                                  (ad_id, user["id"], user["id"]))
        same_campus = loc.in_scope(row["location"], loc.prefix_for_level(user["location"], 1))
        if not (is_mod or row["author_id"] == user["id"] or participant
                or (row["status"] == "open" and same_campus)):
            raise ApiError(404, "Объявление удалено или недоступно")
        return self._ad_view(row, user)

    def my_ads(self, user, status=None):
        sql, args = self._AD_SELECT + "WHERE ads.author_id=?", [user["id"]]
        if status:
            sql += " AND ads.status=?"
            args.append(status)
        return [self._ad_view(r, user) for r in self.db.query(sql + " ORDER BY ads.id DESC", args)]

    def set_status(self, user, ad_id, status):
        """UC-15 «Решено» и UC-16 «Отмена»."""
        if status not in ("solved", "cancelled"):
            raise ApiError(400, "Недопустимый статус")
        with self.db.lock:
            row = self._get_ad_row(ad_id)
            if row["author_id"] != user["id"]:
                raise ApiError(403, "Менять статус может только автор")
            if row["status"] != "open":
                raise ApiError(409, "Объявление уже закрыто")
            self.db.execute("UPDATE ads SET status=? WHERE id=?", (status, ad_id))
            if status == "solved":
                for c in self.db.query("SELECT id, helper_id FROM chats WHERE ad_id=?", (ad_id,)):
                    self._notify(c["helper_id"], "solved", f"Объявление «{row['title']}» отмечено как решённое", c["id"])
        return self._ad_view(self._get_ad_row(ad_id), user)

    # ------------------------------------------------------------ chats (UC-12/13/14)
    def _chat_view(self, c, user):
        partner_id = c["helper_id"] if c["author_id"] == user["id"] else c["author_id"]
        partner = self.db.one("SELECT name FROM users WHERE id=?", (partner_id,))
        last = self.db.one("SELECT text FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
        ad = self.db.one("SELECT title FROM ads WHERE id=?", (c["ad_id"],))
        return {"id": c["id"], "ad_id": c["ad_id"], "ad_title": ad["title"],
                "partner_name": partner["name"], "last_text": last["text"] if last else ""}

    def respond(self, user, ad_id):
        with self.db.lock:
            row = self._get_ad_row(ad_id)
            if row["author_id"] == user["id"]:
                raise ApiError(400, "Нельзя откликнуться на своё объявление")
            if row["status"] != "open":
                raise ApiError(409, "Автор закрыл объявление")
            if not loc.in_scope(row["location"], loc.prefix_for_level(user["location"], 1)):
                raise ApiError(404, "Объявление недоступно")
            chat = self.db.one("SELECT * FROM chats WHERE ad_id=? AND helper_id=?", (ad_id, user["id"]))
            if not chat:
                cid = self.db.execute("INSERT INTO chats(ad_id,author_id,helper_id) VALUES(?,?,?)",
                                      (ad_id, row["author_id"], user["id"]))
                chat = self.db.one("SELECT * FROM chats WHERE id=?", (cid,))
                self._notify(row["author_id"], "response",
                             f"{user['name']} откликнулся на «{row['title']}»", cid)
        return self._chat_view(chat, user)

    def _chat_for(self, user, chat_id):
        chat = self.db.one("SELECT * FROM chats WHERE id=?", (chat_id,))
        if not chat or user["id"] not in (chat["author_id"], chat["helper_id"]):
            raise ApiError(404, "Чат не найден")
        return chat

    def chats(self, user):
        rows = self.db.query("SELECT * FROM chats WHERE author_id=? OR helper_id=? ORDER BY id DESC",
                             (user["id"], user["id"]))
        return [self._chat_view(c, user) for c in rows]

    def messages(self, user, chat_id, after=0):
        self._chat_for(user, chat_id)
        return self.db.query(
            "SELECT messages.id, chat_id, sender_id, users.name AS sender_name, text, messages.created "
            "FROM messages JOIN users ON users.id=sender_id WHERE chat_id=? AND messages.id>? ORDER BY messages.id",
            (chat_id, int(after or 0)))

    def send_message(self, user, chat_id, text):
        chat = self._chat_for(user, chat_id)
        text = _text(text, "Сообщение", 1, 1000)
        mid = self.db.execute("INSERT INTO messages(chat_id,sender_id,text) VALUES(?,?,?)",
                              (chat_id, user["id"], text))
        other = chat["helper_id"] if chat["author_id"] == user["id"] else chat["author_id"]
        self._notify(other, "message", f"{user['name']}: {text[:60]}", chat_id)
        return self.messages(user, chat_id, mid - 1)[0]

    # ------------------------------------------------------- moderation (UC-20/21/22)
    def report(self, user, ad_id, reason):
        row = self._get_ad_row(ad_id)
        if reason not in REPORT_REASONS:
            raise ApiError(400, "Выберите причину жалобы")
        if row["author_id"] == user["id"]:
            raise ApiError(400, "Нельзя пожаловаться на своё объявление")
        if self.db.one("SELECT id FROM reports WHERE ad_id=? AND reporter_id=?", (ad_id, user["id"])):
            raise ApiError(409, "Жалоба уже отправлена")
        self.db.execute("INSERT INTO reports(ad_id,reporter_id,reason) VALUES(?,?,?)", (ad_id, user["id"], reason))
        return {"ok": True}

    @staticmethod
    def _require_moderator(user):
        if user["role"] != ROLE_MODERATOR:
            raise ApiError(403, "Только для модераторов")

    def reports(self, user):
        self._require_moderator(user)
        rows = self.db.query(
            "SELECT r.id, r.reason, r.created, rep.name AS reporter_name, a.id AS ad_id, a.title, a.description, "
            "a.status AS ad_status, au.id AS author_id, au.name AS author_name, au.blocked AS author_blocked "
            "FROM reports r JOIN ads a ON a.id=r.ad_id JOIN users au ON au.id=a.author_id "
            "JOIN users rep ON rep.id=r.reporter_id WHERE r.status='new' ORDER BY r.id")
        return [{
            "id": r["id"], "reason": r["reason"], "created": r["created"], "reporter_name": r["reporter_name"],
            "ad": {"id": r["ad_id"], "title": r["title"], "description": r["description"], "status": r["ad_status"],
                   "author_id": r["author_id"], "author_name": r["author_name"],
                   "author_blocked": bool(r["author_blocked"])},
        } for r in rows]

    def resolve_report(self, user, report_id, action):
        self._require_moderator(user)
        if action not in ("delete", "reject"):
            raise ApiError(400, "Недопустимое действие")
        with self.db.lock:
            rep = self.db.one("SELECT * FROM reports WHERE id=?", (report_id,))
            if not rep:
                raise ApiError(404, "Жалоба не найдена")
            ad = self._get_ad_row(rep["ad_id"])
            if action == "reject":
                self.db.execute("UPDATE reports SET status='rejected' WHERE id=?", (report_id,))
                return {"ok": True}
            if ad["status"] == "removed":
                self.db.execute("UPDATE reports SET status='resolved' WHERE ad_id=?", (ad["id"],))
                raise ApiError(409, "Объявление уже удалено")
            self.db.execute("UPDATE ads SET status='removed' WHERE id=?", (ad["id"],))
            self.db.execute("UPDATE reports SET status='resolved' WHERE ad_id=? AND status='new'", (ad["id"],))
            self._notify(ad["author_id"], "moderation",
                         f"Ваше объявление «{ad['title']}» удалено модератором", ad["id"], force=True)
        return {"ok": True}

    def block_user(self, user, target_id, blocked):
        self._require_moderator(user)
        if target_id == user["id"]:
            raise ApiError(400, "Нельзя заблокировать себя")
        target = self.db.one("SELECT * FROM users WHERE id=?", (target_id,))
        if not target:
            raise ApiError(404, "Пользователь не найден")
        if target["role"] == ROLE_MODERATOR:
            raise ApiError(400, "Нельзя заблокировать модератора")
        self.db.execute("UPDATE users SET blocked=? WHERE id=?", (1 if blocked else 0, target_id))
        return {"ok": True, "blocked": bool(blocked)}

    # ======================================================= платные проекты («Услуги»)
    @staticmethod
    def _int(value, field):
        if isinstance(value, bool):
            raise ApiError(400, f"Поле «{field}»: укажите число")
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            raise ApiError(400, f"Поле «{field}»: укажите число")

    def _job_members(self, job_id):
        return self.db.query(
            "SELECT users.id, users.name FROM job_members JOIN users ON users.id=job_members.user_id "
            "WHERE job_id=? ORDER BY job_members.id", (job_id,))

    _JOB_SELECT = "SELECT jobs.*, users.name AS author_name FROM jobs JOIN users ON users.id=jobs.author_id "

    def _job_view(self, row, user):
        members = self._job_members(row["id"])
        mine = "author" if row["author_id"] == user["id"] else (
            "member" if any(m["id"] == user["id"] for m in members) else "")
        return {
            "id": row["id"], "title": row["title"], "description": row["description"],
            "category": row["category"], "status": row["status"], "location": row["location"],
            "workers_needed": row["workers_needed"], "hours_each": row["hours_each"], "budget": row["budget"],
            "share": row["budget"] // row["workers_needed"],
            "author_id": row["author_id"], "author_name": row["author_name"], "created": row["created"],
            "members": [m["name"] for m in members], "joined": len(members), "my_role": mine,
        }

    def _get_job_row(self, job_id):
        row = self.db.one(self._JOB_SELECT + "WHERE jobs.id=?", (job_id,))
        if not row:
            raise ApiError(404, "Проект не найден")
        return row

    def _campus_ok(self, location, user):
        return loc.in_scope(location, loc.prefix_for_level(user["location"], 1))

    def validate_job(self, data):
        """Правила «только сложная работа»: команда, объём, бюджет, не бытовая просьба."""
        title = _text(data.get("title"), "Заголовок", 5, 80)
        description = _text(data.get("description"), "Описание работ", JOB_MIN_DESC, 2000)
        category = data.get("category")
        if category not in JOB_CATEGORIES:
            raise ApiError(400, "Выберите категорию проекта")
        workers = self._int(data.get("workers_needed"), "Нужно человек")
        hours = self._int(data.get("hours_each"), "Часов на человека")
        budget = self._int(data.get("budget"), "Бюджет, ₽")
        if not JOB_MIN_WORKERS <= workers <= JOB_MAX_WORKERS:
            raise ApiError(400, f"Нужно от {JOB_MIN_WORKERS} до {JOB_MAX_WORKERS} исполнителей: "
                                "платная вкладка только для работ, с которыми один человек не справится")
        if hours < JOB_MIN_HOURS_EACH or hours > 200:
            raise ApiError(400, f"Часов на человека: от {JOB_MIN_HOURS_EACH} до 200")
        if workers * hours < JOB_MIN_TOTAL_HOURS:
            raise ApiError(400, f"Слишком простая работа: в сумме не меньше {JOB_MIN_TOTAL_HOURS} человеко-часов. "
                                "Мелкие просьбы размещайте в бесплатной ленте")
        if budget < JOB_MIN_BUDGET:
            raise ApiError(400, f"Минимальный бюджет проекта — {JOB_MIN_BUDGET} ₽")
        if budget > JOB_MAX_BUDGET:
            raise ApiError(400, f"Максимальный бюджет проекта — {JOB_MAX_BUDGET} ₽")
        if SIMPLE_RE.search(title) or SIMPLE_RE.search(description):
            raise ApiError(400, "Похоже на обычную бытовую просьбу (одолжить, донести, покормить, принести и т.п.). "
                                "За такую помощь платить нельзя — разместите её в бесплатной ленте")
        return {"title": title, "description": description, "category": category,
                "workers_needed": workers, "hours_each": hours, "budget": budget}

    def create_job(self, user, data):
        if user["blocked"]:
            raise ApiError(403, "Вы заблокированы и не можете публиковать проекты")
        v = self.validate_job(data)
        job_id = self.db.execute(
            "INSERT INTO jobs(author_id,title,description,category,workers_needed,hours_each,budget,location) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (user["id"], v["title"], v["description"], v["category"], v["workers_needed"], v["hours_each"],
             v["budget"], user["location"]))
        campus = loc.prefix_for_level(user["location"], 1)
        for n in self.db.query("SELECT id, location FROM users WHERE id<>?", (user["id"],)):
            if loc.in_scope(n["location"], campus):
                self._notify(n["id"], "new_job", f"{user['name']} ищет команду: {v['title']}", job_id)
        return self._job_view(self._get_job_row(job_id), user)

    def job_feed(self, user, params):
        try:
            level = int(params.get("level") or 1)
        except ValueError:
            raise ApiError(400, "Некорректный уровень локации")
        if params.get("mine"):
            rows = self.db.query(
                self._JOB_SELECT + "WHERE jobs.author_id=? OR jobs.id IN "
                "(SELECT job_id FROM job_members WHERE user_id=?) ORDER BY jobs.id DESC",
                (user["id"], user["id"]))
            return [self._job_view(r, user) for r in rows]
        prefix = loc.prefix_for_level(user["location"], level)
        sql, args = self._JOB_SELECT + "WHERE jobs.status='open'", []
        if params.get("category"):
            sql += " AND jobs.category=?"
            args.append(params["category"])
        q = (params.get("q") or "").strip().lower()
        out = []
        for r in self.db.query(sql + " ORDER BY jobs.id DESC LIMIT 500", args):
            if not loc.in_scope(r["location"], prefix):
                continue
            if q and q not in r["title"].lower() and q not in r["description"].lower():
                continue
            out.append(self._job_view(r, user))
        return out

    def get_job(self, user, job_id):
        row = self._get_job_row(job_id)
        view = self._job_view(row, user)
        if not (user["role"] == ROLE_MODERATOR or view["my_role"]
                or (row["status"] == JOB_OPEN and self._campus_ok(row["location"], user))):
            raise ApiError(404, "Проект удалён или недоступен")
        return view

    def join_job(self, user, job_id):
        with self.db.lock:
            row = self._get_job_row(job_id)
            if user["blocked"]:
                raise ApiError(403, "Вы заблокированы")
            if row["author_id"] == user["id"]:
                raise ApiError(400, "Нельзя откликнуться на свой проект")
            if not self._campus_ok(row["location"], user):
                raise ApiError(404, "Проект недоступен")
            if row["status"] == JOB_FULL:
                raise ApiError(409, "Команда уже набрана")
            if row["status"] != JOB_OPEN:
                raise ApiError(409, "Набор в проект закрыт")
            if self.db.one("SELECT id FROM job_members WHERE job_id=? AND user_id=?", (job_id, user["id"])):
                raise ApiError(409, "Вы уже в команде")
            self.db.execute("INSERT INTO job_members(job_id,user_id) VALUES(?,?)", (job_id, user["id"]))
            members = self._job_members(job_id)
            self._notify(row["author_id"], "job_join", f"{user['name']} вступил в команду «{row['title']}»", job_id)
            if len(members) >= row["workers_needed"]:
                self.db.execute("UPDATE jobs SET status=? WHERE id=?", (JOB_FULL, job_id))
                for uid in [row["author_id"]] + [m["id"] for m in members]:
                    self._notify(uid, "job_full", f"Команда проекта «{row['title']}» набрана", job_id)
        return self._job_view(self._get_job_row(job_id), user)

    def leave_job(self, user, job_id):
        with self.db.lock:
            row = self._get_job_row(job_id)
            if not self.db.one("SELECT id FROM job_members WHERE job_id=? AND user_id=?", (job_id, user["id"])):
                raise ApiError(404, "Вы не в команде")
            if row["status"] not in (JOB_OPEN, JOB_FULL):
                raise ApiError(409, "Проект уже закрыт")
            self.db.execute("DELETE FROM job_members WHERE job_id=? AND user_id=?", (job_id, user["id"]))
            if row["status"] == JOB_FULL:
                self.db.execute("UPDATE jobs SET status=? WHERE id=?", (JOB_OPEN, job_id))
            self._notify(row["author_id"], "job_left", f"{user['name']} вышел из команды «{row['title']}»", job_id)
        return self._job_view(self._get_job_row(job_id), user)

    def set_job_status(self, user, job_id, status):
        """«Выполнено» — только при полной команде (один исполнитель = простая работа); «Отмена» — всегда."""
        if status not in (JOB_DONE, JOB_CANCELLED):
            raise ApiError(400, "Недопустимый статус")
        with self.db.lock:
            row = self._get_job_row(job_id)
            if row["author_id"] != user["id"]:
                raise ApiError(403, "Менять статус может только автор")
            if row["status"] not in (JOB_OPEN, JOB_FULL):
                raise ApiError(409, "Проект уже закрыт")
            if status == JOB_DONE and row["status"] != JOB_FULL:
                raise ApiError(409, "Завершить можно только проект с набранной командой")
            self.db.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
            word = "завершён" if status == JOB_DONE else "отменён"
            for m in self._job_members(job_id):
                self._notify(m["id"], "job_" + status, f"Проект «{row['title']}» {word}", job_id)
        return self._job_view(self._get_job_row(job_id), user)

    def _job_participant(self, user, job_id):
        row = self._get_job_row(job_id)
        if row["author_id"] != user["id"] and not self.db.one(
                "SELECT id FROM job_members WHERE job_id=? AND user_id=?", (job_id, user["id"])):
            raise ApiError(404, "Чат проекта недоступен")
        return row

    def job_messages(self, user, job_id, after=0):
        self._job_participant(user, job_id)
        return self.db.query(
            "SELECT job_messages.id, job_id AS chat_id, sender_id, users.name AS sender_name, text, "
            "job_messages.created FROM job_messages JOIN users ON users.id=sender_id "
            "WHERE job_id=? AND job_messages.id>? ORDER BY job_messages.id", (job_id, int(after or 0)))

    def send_job_message(self, user, job_id, text):
        row = self._job_participant(user, job_id)
        text = _text(text, "Сообщение", 1, 1000)
        mid = self.db.execute("INSERT INTO job_messages(job_id,sender_id,text) VALUES(?,?,?)",
                              (job_id, user["id"], text))
        for uid in {row["author_id"]} | {m["id"] for m in self._job_members(job_id)}:
            if uid != user["id"]:
                self._notify(uid, "job_message", f"{row['title'][:25]} · {user['name']}: {text[:50]}", job_id)
        return self.job_messages(user, job_id, mid - 1)[0]

    def job_chat_info(self, user, job_id):
        row = self._job_participant(user, job_id)
        return {"id": job_id, "title": row["title"], "participants": len(self._job_members(job_id)) + 1}

    def my_job_chats(self, user):
        out = []
        for j in self.job_feed(user, {"mine": "1"}):
            if j["status"] in (JOB_OPEN, JOB_FULL):
                out.append({"id": j["id"], "title": j["title"], "participants": j["joined"] + 1})
        return out

    # ---- жалобы на проекты (модерация)
    def report_job(self, user, job_id, reason):
        row = self._get_job_row(job_id)
        if reason not in JOB_REPORT_REASONS:
            raise ApiError(400, "Выберите причину жалобы")
        if row["author_id"] == user["id"]:
            raise ApiError(400, "Нельзя пожаловаться на свой проект")
        if self.db.one("SELECT id FROM job_reports WHERE job_id=? AND reporter_id=?", (job_id, user["id"])):
            raise ApiError(409, "Жалоба уже отправлена")
        self.db.execute("INSERT INTO job_reports(job_id,reporter_id,reason) VALUES(?,?,?)",
                        (job_id, user["id"], reason))
        return {"ok": True}

    def job_reports(self, user):
        self._require_moderator(user)
        rows = self.db.query(
            "SELECT r.id, r.reason, r.created, rep.name AS reporter_name, j.id AS job_id, j.title, j.description, "
            "j.budget, au.id AS author_id, au.name AS author_name, au.blocked AS author_blocked "
            "FROM job_reports r JOIN jobs j ON j.id=r.job_id JOIN users au ON au.id=j.author_id "
            "JOIN users rep ON rep.id=r.reporter_id WHERE r.status='new' ORDER BY r.id")
        return [{"id": r["id"], "reason": r["reason"], "created": r["created"],
                 "reporter_name": r["reporter_name"], "job_id": r["job_id"], "title": r["title"],
                 "description": r["description"], "budget": r["budget"], "author_id": r["author_id"],
                 "author_name": r["author_name"], "author_blocked": bool(r["author_blocked"])} for r in rows]

    def resolve_job_report(self, user, report_id, action):
        self._require_moderator(user)
        if action not in ("delete", "reject"):
            raise ApiError(400, "Недопустимое действие")
        with self.db.lock:
            rep = self.db.one("SELECT * FROM job_reports WHERE id=?", (report_id,))
            if not rep:
                raise ApiError(404, "Жалоба не найдена")
            row = self._get_job_row(rep["job_id"])
            if action == "reject":
                self.db.execute("UPDATE job_reports SET status='rejected' WHERE id=?", (report_id,))
                return {"ok": True}
            if row["status"] == JOB_REMOVED:
                self.db.execute("UPDATE job_reports SET status='resolved' WHERE job_id=?", (row["id"],))
                raise ApiError(409, "Проект уже удалён")
            self.db.execute("UPDATE jobs SET status=? WHERE id=?", (JOB_REMOVED, row["id"]))
            self.db.execute("UPDATE job_reports SET status='resolved' WHERE job_id=? AND status='new'", (row["id"],))
            for uid in [row["author_id"]] + [m["id"] for m in self._job_members(row["id"])]:
                self._notify(uid, "moderation", f"Проект «{row['title']}» удалён модератором", row["id"], force=True)
        return {"ok": True}

