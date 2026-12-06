"""Infrastructure: локальная эмуляция сервера (всё хранится на телефоне, SQLite в каталоге приложения)."""
from server.router import dispatch
from server.services import ApiError

from ..domain.errors import AppError, AuthError


class LocalClient:
    """Тот же интерфейс, что был у REST-клиента, но запросы обрабатываются в процессе приложения."""

    def __init__(self, service):
        self.service = service
        self.token = ""

    def configure(self, token=""):
        self.token = token

    def request(self, method, path, body=None, params=None, auth=True):
        token = self.token if auth else ""
        query = {k: str(v) for k, v in (params or {}).items() if v is not None}
        try:
            return dispatch(self.service, method, "/api" + path, query, dict(body or {}), token)
        except ApiError as e:
            if e.status == 401 and token:
                raise AuthError(e.message, 401)
            raise AppError(e.message, e.status)
        except AppError:
            raise
        except Exception:
            raise AppError("Внутренняя ошибка приложения", 500)
