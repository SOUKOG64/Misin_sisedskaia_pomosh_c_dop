"""Application: сценарии (SAD 5.2). Не зависят от UI, ходят в репозитории Domain."""
from ..domain import entities as E
from ..domain.entities import AD_TYPES, CATEGORIES, REPORT_REASONS, AdFilter
from ..domain.errors import ValidationError


class AuthUseCases:
    def __init__(self, users):
        self.users = users

    def locations(self):
        return self.users.locations()

    def register(self, name, password, location):
        name = (name or "").strip()
        if len(name) < 2:
            raise ValidationError("Введите имя (не менее 2 символов)")
        if len(password or "") < 4:
            raise ValidationError("Пароль: не менее 4 символов")
        if not location or "/" not in location:
            raise ValidationError("Укажите локацию (минимум до дома)")
        return self.users.register(name, password, location)

    def login(self, name, password):
        if not (name or "").strip() or not password:
            raise ValidationError("Введите имя и пароль")
        return self.users.login(name.strip(), password)

    def restore(self):
        return self.users.restore()

    def logout(self):
        return self.users.logout()

    def update_profile(self, name, location, notify):
        name = (name or "").strip()
        if len(name) < 2:
            raise ValidationError("Введите имя (не менее 2 символов)")
        if not location or "/" not in location:
            raise ValidationError("Укажите локацию (минимум до дома)")
        return self.users.update_profile(name, location, bool(notify))


class CreateAdUseCase:
    def __init__(self, ads):
        self.ads = ads

    def execute(self, ad_type, title, description, category):
        if ad_type not in AD_TYPES:
            raise ValidationError("Неизвестный тип объявления")
        title, description = (title or "").strip(), (description or "").strip()
        if len(title) < 3:
            raise ValidationError("Введите заголовок (не менее 3 символов)")
        if not description:
            raise ValidationError("Введите текст объявления")
        if category not in CATEGORIES:
            raise ValidationError("Выберите категорию")
        return self.ads.create(ad_type, title, description, category)


class FeedUseCases:
    def __init__(self, ads):
        self.ads = ads

    def feed(self, flt: AdFilter):
        return self.ads.feed(flt)

    def get(self, ad_id):
        return self.ads.get(ad_id)

    def mine(self, status=""):
        return self.ads.mine(status)


class RespondToAdUseCase:
    def __init__(self, ads):
        self.ads = ads

    def execute(self, ad_id):
        return self.ads.respond(ad_id)


class CloseAdUseCase:
    def __init__(self, ads):
        self.ads = ads

    def solve(self, ad_id):
        return self.ads.set_status(ad_id, "solved")

    def cancel(self, ad_id):
        return self.ads.set_status(ad_id, "cancelled")


class ReportAdUseCase:
    def __init__(self, ads):
        self.ads = ads

    def execute(self, ad_id, reason):
        if reason not in REPORT_REASONS:
            raise ValidationError("Выберите причину жалобы")
        return self.ads.report(ad_id, reason)


class ChatUseCases:
    def __init__(self, chats):
        self.chats = chats

    def list(self):
        return self.chats.chats()

    def history(self, chat_id, after=0, group=False):
        return self.chats.messages(chat_id, after, group)


class SendMessageUseCase:
    def __init__(self, chats):
        self.chats = chats

    def execute(self, chat_id, text, group=False):
        text = (text or "").strip()
        if not text:
            raise ValidationError("Введите сообщение")
        if len(text) > 1000:
            raise ValidationError("Сообщение слишком длинное (максимум 1000 символов)")
        return self.chats.send(chat_id, text, group)


class ModerateAdUseCase:
    def __init__(self, moderation):
        self.moderation = moderation

    def reports(self):
        return self.moderation.reports()

    def delete_ad(self, report_id):
        return self.moderation.resolve(report_id, "delete")

    def reject(self, report_id):
        return self.moderation.resolve(report_id, "reject")

    def block(self, user_id, blocked=True):
        return self.moderation.block(user_id, blocked)

    def job_reports(self):
        return self.moderation.job_reports()

    def delete_job(self, report_id):
        return self.moderation.resolve_job_report(report_id, "delete")

    def reject_job(self, report_id):
        return self.moderation.resolve_job_report(report_id, "reject")


class PollNotificationsUseCase:
    def __init__(self, notifications):
        self.notifications = notifications

    def execute(self):
        return self.notifications.poll()


def _to_int(value, field):
    try:
        return int(str(value).strip().replace(" ", ""))
    except (TypeError, ValueError):
        raise ValidationError(f"«{field}»: введите целое число")


class CreateJobUseCase:
    """Платный проект: только сложная работа для команды (правила дублируют серверные)."""

    def __init__(self, jobs):
        self.jobs = jobs

    def execute(self, title, description, category, workers, hours, budget):
        title, description = (title or "").strip(), (description or "").strip()
        if len(title) < 5:
            raise ValidationError("Введите заголовок (не менее 5 символов)")
        if len(description) < E.JOB_MIN_DESC:
            raise ValidationError(f"Опишите объём работ подробнее (не менее {E.JOB_MIN_DESC} символов)")
        if category not in E.JOB_CATEGORIES:
            raise ValidationError("Выберите категорию проекта")
        workers, hours = _to_int(workers, "Нужно человек"), _to_int(hours, "Часов на человека")
        budget = _to_int(budget, "Бюджет, ₽")
        if not E.JOB_MIN_WORKERS <= workers <= E.JOB_MAX_WORKERS:
            raise ValidationError(f"Нужно от {E.JOB_MIN_WORKERS} до {E.JOB_MAX_WORKERS} исполнителей: "
                                  "платная вкладка только для работ, с которыми один человек не справится")
        if hours < E.JOB_MIN_HOURS_EACH:
            raise ValidationError(f"Часов на человека: не меньше {E.JOB_MIN_HOURS_EACH}")
        if workers * hours < E.JOB_MIN_TOTAL_HOURS:
            raise ValidationError(f"Слишком простая работа: в сумме не меньше {E.JOB_MIN_TOTAL_HOURS} "
                                  "человеко-часов. Мелкие просьбы размещайте в бесплатной ленте")
        if budget < E.JOB_MIN_BUDGET:
            raise ValidationError(f"Минимальный бюджет проекта — {E.JOB_MIN_BUDGET} ₽")
        return self.jobs.create(title, description, category, workers, hours, budget)


class JobUseCases:
    def __init__(self, jobs):
        self.jobs = jobs

    def feed(self, flt):
        return self.jobs.feed(flt)

    def get(self, job_id):
        return self.jobs.get(job_id)

    def join(self, job_id):
        return self.jobs.join(job_id)

    def leave(self, job_id):
        return self.jobs.leave(job_id)

    def finish(self, job_id):
        return self.jobs.set_status(job_id, "done")

    def cancel(self, job_id):
        return self.jobs.set_status(job_id, "cancelled")

    def report(self, job_id, reason):
        if reason not in E.JOB_REPORT_REASONS:
            raise ValidationError("Выберите причину жалобы")
        return self.jobs.report(job_id, reason)

    def group_chat(self, job_id):
        return self.jobs.group_chat(job_id)
