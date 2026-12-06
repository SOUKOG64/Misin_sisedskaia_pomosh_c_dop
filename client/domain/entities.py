"""Domain: сущности и справочники (SAD 5.2: User, Ad, Chat, Message, Location, Category)."""
from dataclasses import dataclass
from typing import Optional

CATEGORIES = ["Ремонт", "Доставка", "Уборка", "Животные", "Другое"]
AD_TYPES = {"need": "Прошу помощь", "offer": "Могу помочь"}
STATUS_LABELS = {"open": "Открыто", "solved": "Решено", "cancelled": "Отменено", "removed": "Удалено модератором"}
LEVELS = {1: "Кампус", 2: "Дом", 3: "Подъезд", 4: "Этаж"}
REPORT_REASONS = ["Спам", "Платные услуги", "Оскорбления", "Другое"]
ROLE_MODERATOR = "moderator"

# Платные групповые проекты («Услуги»). Правила дублируют серверные, чтобы ошибки видны до отправки.
JOB_CATEGORIES = ["Ремонт квартиры", "Переезд и перевозка мебели", "Уборка после ремонта",
                  "Благоустройство двора", "Монтаж и сборка", "Другое крупное"]
JOB_STATUS_LABELS = {"open": "Набор команды", "in_progress": "Команда набрана", "done": "Выполнено",
                     "cancelled": "Отменено", "removed": "Удалено модератором"}
JOB_REPORT_REASONS = ["Простая работа за деньги", "Спам", "Оскорбления", "Другое"]
JOB_MIN_WORKERS, JOB_MAX_WORKERS = 2, 10
JOB_MIN_HOURS_EACH, JOB_MIN_TOTAL_HOURS = 2, 8
JOB_MIN_BUDGET, JOB_MAX_BUDGET = 3000, 1_000_000
JOB_MIN_DESC = 40


@dataclass
class User:
    id: int
    name: str
    role: str
    location: str
    notify: bool = True
    blocked: bool = False

    @property
    def is_moderator(self):
        return self.role == ROLE_MODERATOR


@dataclass
class Ad:
    id: int
    type: str
    title: str
    description: str
    category: str
    status: str
    location: str
    author_id: int
    author_name: str
    created: str
    my_chat_id: Optional[int] = None


@dataclass
class Chat:
    id: int
    ad_id: int
    ad_title: str
    partner_name: str
    last_text: str = ""
    job_id: Optional[int] = None  # не None — групповой чат платного проекта (id чата = id проекта)

    @property
    def is_group(self):
        return self.job_id is not None


@dataclass
class Job:
    id: int
    title: str
    description: str
    category: str
    status: str
    location: str
    workers_needed: int
    hours_each: int
    budget: int
    share: int
    author_id: int
    author_name: str
    created: str
    members: list
    joined: int
    my_role: str = ""  # "author" | "member" | ""

    @property
    def slots_left(self):
        return max(0, self.workers_needed - self.joined)


@dataclass
class JobReport:
    id: int
    reason: str
    created: str
    reporter_name: str
    job_id: int
    title: str
    description: str
    budget: int
    author_id: int
    author_name: str
    author_blocked: bool


@dataclass
class Message:
    id: int
    chat_id: int
    sender_id: int
    sender_name: str
    text: str
    created: str


@dataclass
class Report:
    id: int
    reason: str
    created: str
    reporter_name: str
    ad_id: int
    ad_title: str
    ad_description: str
    author_id: int
    author_name: str
    author_blocked: bool


@dataclass
class Notification:
    id: int
    kind: str
    text: str
    ref_id: Optional[int] = None


@dataclass
class JobFilter:
    level: int = 1
    category: str = ""
    query: str = ""
    mine: bool = False


@dataclass
class AdFilter:
    level: int = 2
    type: str = ""
    category: str = ""
    query: str = ""
