"""Composition root: сборка зависимостей слоёв."""
import os
from types import SimpleNamespace

from server.db import Database
from server.seed import seed_demo
from server.services import Service

from .application import usecases as uc
from .infrastructure import repositories as impl
from .infrastructure.local import LocalClient
from .infrastructure.session import SessionStore


def build_container(data_dir, service=None):
    """service — общий локальный «сервер» (нужен тестам); по умолчанию БД лежит в data_dir."""
    if service is None:
        os.makedirs(data_dir, exist_ok=True)
        service = Service(Database(os.path.join(data_dir, "neighbors.db")))
        service.ensure_moderator()
        seed_demo(service)
    net = LocalClient(service)
    users = impl.UserRepositoryImpl(net, SessionStore(data_dir))
    ads = impl.AdRepositoryImpl(net)
    chats = impl.ChatRepositoryImpl(net)
    jobs = impl.JobRepositoryImpl(net)
    return SimpleNamespace(
        auth=uc.AuthUseCases(users),
        create_ad=uc.CreateAdUseCase(ads),
        feed=uc.FeedUseCases(ads),
        respond=uc.RespondToAdUseCase(ads),
        close=uc.CloseAdUseCase(ads),
        report=uc.ReportAdUseCase(ads),
        create_job=uc.CreateJobUseCase(jobs),
        jobs=uc.JobUseCases(jobs),
        chats=uc.ChatUseCases(chats),
        send=uc.SendMessageUseCase(chats),
        moderate=uc.ModerateAdUseCase(impl.ModerationRepositoryImpl(net)),
        notifications=uc.PollNotificationsUseCase(impl.NotificationRepositoryImpl(net)),
    )
