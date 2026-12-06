"""Сквозная проверка клиентских слоёв (use cases + репозитории + ViewModel) против локального сервиса."""
import tempfile
import unittest

from client.di import build_container
from client.domain.entities import AdFilter
from client.presentation import viewmodels as vm
from server.db import Database
from server.services import Service

HOME = "Кампус Север/Дом 1/Подъезд 1/Этаж 2"


def make_client(service, tmp):
    c = build_container(tmp, service)
    r = vm.sync_runner
    state = {"user": None}
    get_user, set_user = (lambda: state["user"]), (lambda u: state.update(user=u))
    auth = vm.AuthViewModel(r, c.auth)
    return c, r, state, get_user, set_user, auth


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service(Database(":memory:"))
        cls.service.ensure_moderator()

    def test_scenarios(self):
        t1, t2 = tempfile.mkdtemp(), tempfile.mkdtemp()
        c1, r1, s1, gu1, su1, auth1 = make_client(self.service, t1)
        c2, r2, s2, gu2, su2, auth2 = make_client(self.service, t2)

        # регистрация: валидация на клиенте и загрузка локаций
        auth1.toggle_mode()
        auth1.load_locations()
        self.assertTrue(auth1.locations and auth1.locations[0]["children"])
        auth1.submit("anna", "12", HOME)
        self.assertIn("Пароль", auth1.error)
        auth1.submit("anna", "1234", "")
        self.assertIn("локацию", auth1.error)
        auth1.submit("anna", "1234", HOME)
        self.assertEqual((auth1.error, auth1.user.name), ("", "anna"))
        su1(auth1.user)
        auth2.toggle_mode()
        auth2.submit("boris", "1234", "Кампус Север/Дом 1/Подъезд 2/Этаж 4")
        su2(auth2.user)

        # неверный вход и нет соединения
        auth3 = vm.AuthViewModel(r1, c1.auth)
        auth3.submit("anna", "bad")
        self.assertEqual(auth3.error, "Неверное имя или пароль")
        c1.auth.login("anna", "1234")  # вернуть конфигурацию клиента 1

        # восстановление сессии
        c1b = build_container(t1, self.service)
        authr = vm.AuthViewModel(r1, c1b.auth)
        authr.restore()
        self.assertEqual(authr.user.name, "anna")

        # создание объявления (UC-04/05) и фильтры (UC-07..10)
        create = vm.CreateAdViewModel(r1, c1.create_ad)
        create.start("need")
        create.publish("ab", "текст", "Ремонт")
        self.assertIn("заголовок", create.error)
        create.publish("Нужна дрель", "", "Ремонт")
        self.assertIn("текст", create.error)
        create.publish("Нужна дрель", "Верну сегодня", "Ремонт")
        self.assertEqual((create.error, create.created.status), ("", "open"))
        create.publish("Куплю ведро", "Заплачу 300 руб", "Другое")
        self.assertIn("Платные", create.error)
        create.start("offer")
        create.publish("Помогу с сумками", "Подъезд 1", "Доставка")

        feed = vm.FeedViewModel(r2, c2.feed)
        feed.refresh()
        self.assertEqual(len(feed.ads), 2)
        feed.set_filter(type="offer")
        self.assertEqual([a.title for a in feed.ads], ["Помогу с сумками"])
        feed.set_filter(type="", query="дрель")
        self.assertEqual(len(feed.ads), 1)
        feed.set_filter(query="", level=3)
        self.assertEqual(len(feed.ads), 0)  # boris в другом подъезде

        # отклик, чат, уведомления (UC-12/13/18)
        feed.set_filter(level=2)
        ad = next(a for a in feed.ads if a.title == "Нужна дрель")
        det = vm.AdDetailViewModel(r2, c2.feed, c2.respond, c2.close, c2.report, gu2)
        det.show(ad)
        self.assertTrue(det.can_respond and not det.is_author)
        got = []
        det.respond(got.append)
        chat = got[0]
        chatvm = vm.ChatViewModel(r2, c2.chats, c2.send, gu2)
        chatvm.open(chat)
        chatvm.send("   ")
        self.assertIn("сообщение", chatvm.error)
        chatvm.send("Привет, принесу!")
        self.assertEqual(len(chatvm.messages), 1)

        sess1 = vm.SessionViewModel(r1, c1.auth, c1.notifications)
        seen = []
        sess1.poll(seen.extend)
        self.assertTrue(any(n.kind == "response" for n in seen))
        self.assertTrue(any(n.kind == "message" for n in seen))

        lst = vm.ChatListViewModel(r1, c1.chats)
        lst.refresh()
        self.assertEqual(lst.chats[0].partner_name, "boris")
        chat1 = vm.ChatViewModel(r1, c1.chats, c1.send, gu1)
        chat1.open(lst.chats[0])
        chat1.send("Спасибо!")
        chatvm.refresh(silent=True)
        self.assertEqual([m.text for m in chatvm.messages], ["Привет, принесу!", "Спасибо!"])

        # «Решено» автором, архив (UC-15/17), жалоба и модерация (UC-20/21/22)
        det1 = vm.AdDetailViewModel(r1, c1.feed, c1.respond, c1.close, c1.report, gu1)
        det1.show(ad)
        self.assertTrue(det1.is_author and not det1.can_respond)
        det1.solve()
        self.assertEqual(det1.ad.status, "solved")
        det1.solve()
        self.assertEqual(det1.error, "Объявление уже закрыто")
        prof = vm.ProfileViewModel(r1, c1.auth, c1.feed, gu1, su1)
        prof.load_archive("solved")
        self.assertEqual(len(prof.my_ads), 1)
        prof.save("Anna K", HOME, False)
        self.assertEqual((s1["user"].name, s1["user"].notify), ("Anna K", False))

        offer = next(a for a in c2.feed.feed(AdFilter()) if a.type == "offer")
        det2 = vm.AdDetailViewModel(r2, c2.feed, c2.respond, c2.close, c2.report, gu2)
        det2.show(c1.feed.get(offer.id))
        det2.report("Спам")  # boris сам не автор? offer создан anna, значит можно
        self.assertEqual(det2.error, "")
        det2.report("Спам")
        self.assertEqual(det2.error, "Жалоба уже отправлена")

        cm, rm, sm, gum, sum_, authm = make_client(self.service, tempfile.mkdtemp())
        authm.submit("moderator", "moderator")
        sum_(authm.user)
        self.assertTrue(authm.user.is_moderator)
        mod = vm.ModerationViewModel(rm, cm.moderate)
        mod.refresh()
        self.assertEqual(len(mod.reports), 1)
        author_id = mod.reports[0].author_id
        mod.block(author_id, True)
        mod.delete_ad(mod.reports[0].id)
        self.assertEqual(mod.reports, [])
        create.start("need")
        create.publish("Ещё одно", "текст", "Другое")
        self.assertIn("заблокированы", create.error)
        self.assertEqual(len(c1.feed.mine("removed")), 1)

        # загрузка справочника локаций не должна сбрасывать сессию (регрессия)
        c2.auth.locations()
        self.assertEqual(len(c2.feed.mine("")), 0)

        # выход и недействительная сессия
        sess = vm.SessionViewModel(r2, c2.auth, c2.notifications)
        sess.logout()
        self.assertEqual(c2.auth.users.store.load()["token"], "")
        c2.auth.login("boris", "1234")
        c2.auth.users.net.token = "expired"
        lost = []
        vm.ViewModel.on_auth_lost = lambda: lost.append(1)
        try:
            vm.FeedViewModel(r2, c2.feed).refresh()
        finally:
            vm.ViewModel.on_auth_lost = None
        self.assertEqual(lost, [1])

    def test_paid_jobs(self):
        ca, ra, sa, gua, sua, autha = make_client(self.service, tempfile.mkdtemp())
        cb, rb, sb, gub, sub_, authb = make_client(self.service, tempfile.mkdtemp())
        cc, rc, sc, guc, suc, authc = make_client(self.service, tempfile.mkdtemp())
        for auth, name, loc, setu in [(autha, "jo_a", HOME, sua), (authb, "jo_b", HOME, sub_),
                                      (authc, "jo_c", "Кампус Север/Дом 2/Подъезд 1/Этаж 1", suc)]:
            auth.toggle_mode()
            auth.submit(name, "1234", loc)
            setu(auth.user)

        create = vm.CreateJobViewModel(ra, ca.create_job)
        long_text = "Разобрать три шкафа и диван, вынести во двор и погрузить в машину."
        for args, word in [(("Шкаф", long_text, "Переезд и перевозка мебели", 3, 3, 6000), "заголовок"),
                           (("Вывезти мебель", "коротко", "Переезд и перевозка мебели", 3, 3, 6000), "подробнее"),
                           (("Вывезти мебель", long_text, "", 3, 3, 6000), "категорию"),
                           (("Вывезти мебель", long_text, "Переезд и перевозка мебели", 1, 10, 6000), "исполнител"),
                           (("Вывезти мебель", long_text, "Переезд и перевозка мебели", 2, 2, 6000), "простая"),
                           (("Вывезти мебель", long_text, "Переезд и перевозка мебели", 3, 3, 100), "бюджет"),
                           (("Вывезти мебель", long_text, "Переезд и перевозка мебели", 3, "x", 6000), "число")]:
            create.publish(*args)
            self.assertIn(word.lower(), create.error.lower(), args)
        create.publish("Донести сумки", long_text + " Сумки и продукты.", "Другое крупное", 3, 3, 6000)
        self.assertIn("бытовую", create.error)  # сервер: бытовая просьба
        create.publish("Вывезти мебель", long_text, "Переезд и перевозка мебели", "3", "3", "6 000")
        self.assertEqual((create.error, create.created.joined, create.created.my_role), ("", 0, "author"))

        feed_b = vm.JobFeedViewModel(rb, cb.jobs)
        feed_b.refresh()
        job = feed_b.jobs[0]
        det_b = vm.JobDetailViewModel(rb, cb.jobs, gub)
        det_b.show(job)
        self.assertTrue(det_b.can_join and not det_b.is_author)
        det_b.join()
        self.assertTrue(det_b.is_member and not det_b.can_join)
        det_a = vm.JobDetailViewModel(ra, ca.jobs, gua)
        det_a.show(create.created)
        self.assertTrue(det_a.is_author and not det_a.can_finish)
        det_a.finish()
        self.assertIn("набранной командой", det_a.error)
        det_c = vm.JobDetailViewModel(rc, cc.jobs, guc)
        det_c.show(cc.jobs.get(job.id))
        det_c.join()
        self.assertEqual(det_c.job.joined, 2)
        # третий исполнитель
        cd, rd, sd, gud, sud, authd = make_client(self.service, tempfile.mkdtemp())
        authd.toggle_mode()
        authd.submit("jo_d", "1234", HOME)
        sud(authd.user)
        det_d = vm.JobDetailViewModel(rd, cd.jobs, gud)
        det_d.show(cd.jobs.get(job.id))
        det_d.join()
        self.assertEqual(det_d.job.status, "in_progress")
        det_a.show(det_a.job)
        self.assertTrue(det_a.can_finish)

        # групповой чат
        got = []
        det_b.open_chat(got.append)
        chat_vm = vm.ChatViewModel(rb, cb.chats, cb.send, gub)
        chat_vm.open(got[0])
        chat_vm.send("Привет, команда!")
        got_a = []
        det_a.open_chat(got_a.append)
        chat_a = vm.ChatViewModel(ra, ca.chats, ca.send, gua)
        chat_a.open(got_a[0])
        self.assertEqual([m.text for m in chat_a.messages], ["Привет, команда!"])

        det_a.report("Спам")
        self.assertIn("свой", det_a.error)
        det_c.report("Простая работа за деньги")
        self.assertEqual(det_c.error, "")
        cm, rm, sm, gum, sum_, authm = make_client(self.service, tempfile.mkdtemp())
        authm.submit("moderator", "moderator")
        sum_(authm.user)
        mod = vm.ModerationViewModel(rm, cm.moderate)
        mod.refresh()
        self.assertEqual(len(mod.job_reports), 1)
        mod.delete_job(mod.job_reports[0].id)
        self.assertEqual(mod.job_reports, [])
        det_a.finish()
        self.assertIn("закрыт", det_a.error)


if __name__ == "__main__":
    unittest.main()
