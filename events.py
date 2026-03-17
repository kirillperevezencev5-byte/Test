import threading
import time
import random
import json
from datetime import datetime, timedelta
from utils import now, create_beautiful_message, cooldown_ok, format_time
from config import *
from keyboards import main_ikb

class EventManager:
    def __init__(self, bot, db, chat_id, chat_systems_ref=None):
        self.bot = bot
        self.db = db
        self.chat_id = chat_id
        self.chat_systems_ref = chat_systems_ref
        self.running = True
        self.start_background_tasks()

    def start_background_tasks(self):
        """Запускает фоновые задачи"""
        # Проверка здоровья каждую минуту
        threading.Thread(target=self.health_regen_task, daemon=True).start()

        # Проверка карцера каждые 30 секунд
        threading.Thread(target=self.check_carcer_task, daemon=True).start()

        # Проверка баффов/дебаффов каждые 30 секунд
        threading.Thread(target=self.check_buffs_task, daemon=True).start()

        # Глобальные события каждые 3 часа по расписанию (00:00, 03:00, 06:00, ...)
        threading.Thread(target=self.scheduled_global_event_task, daemon=True).start()

        # Очистка просроченных приглашений
        threading.Thread(target=self.cleanup_expired_invitations_task, daemon=True).start()

        # Ежедневный пересчёт экономики (запускается в 00:05 каждый день)
        threading.Thread(target=self.daily_update_task, daemon=True).start()

    def health_regen_task(self):
        """Регенерация здоровья"""
        while self.running:
            time.sleep(60)
            try:
                current_time = now()
                users = self.db.get_all_users(self.chat_id)
                for user in users:
                    if user.get("is_in_carcer", 0) == 1 and user.get("carcer_until", 0) > current_time:
                        continue
                    regen_amount = HEALTH_REGEN_PER_HOUR // 60
                    if regen_amount != 0 and user["health"] < MAX_HEALTH:
                        new_health = min(MAX_HEALTH, user["health"] + regen_amount)
                        if new_health != user["health"]:
                            self.db.update_user(user["user_id"], self.chat_id, health=new_health)
            except Exception as e:
                print(f"Ошибка в health_regen_task: {e}")

    def check_carcer_task(self):
        """Проверка карцера"""
        while self.running:
            time.sleep(30)
            try:
                current_time = now()
                users_in_carcer = self.db.get_users_in_carcer(self.chat_id, current_time)
                for user in users_in_carcer:
                    if user["carcer_until"] <= current_time:
                        healed_health = min(MAX_HEALTH, user["health"] + CARCER_HEAL_RATE)
                        self.db.update_user(
                            user["user_id"], self.chat_id,
                            is_in_carcer=0,
                            carcer_until=0,
                            health=healed_health
                        )
                        try:
                            self.bot.send_message(
                                user["user_id"],
                                create_beautiful_message(
                                    "🔓 ВЫШЕЛ ИЗ КАРЦЕРА",
                                    f"Ты отбыл наказание и вышел из карцера!\n"
                                    f"❤️ Здоровье восстановлено до {healed_health}\n"
                                    f"⚠️ Впредь будь осторожнее!",
                                    "💪 Возвращайся к делам!"
                                ),
                                reply_markup=main_ikb()
                            )
                        except BaseException:
                            pass
            except Exception as e:
                print(f"Ошибка в check_carcer_task: {e}")

    def cleanup_expired_invitations_task(self):
        """Очистка просроченных приглашений"""
        while self.running:
            time.sleep(60)
            try:
                self.db.cleanup_expired_invitations()
            except Exception as e:
                print(f"Ошибка в cleanup_expired_invitations_task: {e}")

    def check_buffs_task(self):
        """Проверяет истечение баффов/дебаффов"""
        while self.running:
            time.sleep(30)
            try:
                current_time = now()
                users_with_buffs = self.db.get_users_with_active_buffs(self.chat_id, current_time)
                for user in users_with_buffs:
                    if user["buffs_until"] <= current_time:
                        self.db.update_user(
                            user["user_id"], self.chat_id,
                            active_buffs="[]",
                            active_debuffs="[]",
                            buffs_until=0
                        )
                        try:
                            self.bot.send_message(
                                user["user_id"],
                                "⏰ Срок действия баффов/дебаффов истек!",
                                reply_markup=main_ikb()
                            )
                        except BaseException:
                            pass
            except Exception as e:
                print(f"Ошибка в check_buffs_task: {e}")

    def scheduled_global_event_task(self):
        """
        Глобальные события строго по расписанию: 00:00, 03:00, 06:00, 09:00, 12:00, 15:00, 18:00, 21:00
        """
        while self.running:
            try:
                now_time = datetime.now()
                current_hour = now_time.hour
                next_hour = ((current_hour // 3) + 1) * 3
                if next_hour >= 24:
                    next_hour = 0
                    next_run = now_time.replace(hour=next_hour, minute=0, second=0, microsecond=0) + timedelta(days=1)
                else:
                    next_run = now_time.replace(hour=next_hour, minute=0, second=0, microsecond=0)
                sleep_seconds = (next_run - now_time).total_seconds()
                print(f"Следующее глобальное событие в {next_run.strftime('%H:%M')}, через {sleep_seconds/3600:.1f} часов")
                time.sleep(sleep_seconds)
                # Запускаем глобальное событие (со случайным шансом)
                self.trigger_global_event()
            except Exception as e:
                print(f"Ошибка в scheduled_global_event_task: {e}")
                time.sleep(60)

    def daily_update_task(self):
        """Ежедневный пересчёт экономики в 00:05"""
        while self.running:
            try:
                now_time = datetime.now()
                next_run = now_time.replace(hour=0, minute=5, second=0, microsecond=0)
                if now_time >= next_run:
                    next_run += timedelta(days=1)
                sleep_seconds = (next_run - now_time).total_seconds()
                print(f"Следующий daily_update через {sleep_seconds/3600:.1f} часов")
                time.sleep(sleep_seconds)
                if self.chat_systems_ref:
                    for chat_id, systems in self.chat_systems_ref.items():
                        try:
                            if hasattr(systems, 'economy_manager') and systems.economy_manager:
                                systems.economy_manager.daily_update()
                                print(f"Daily update completed for chat {chat_id}")
                        except Exception as e:
                            print(f"Error in daily_update for chat {chat_id}: {e}")
            except Exception as e:
                print(f"Error in daily_update_task: {e}")
                time.sleep(60)

    def trigger_global_event(self, force=False):
        """
        Глобальное событие для всего чата.
        Если force=True, событие происходит всегда (для админской команды).
        """
        events = [
            self.event_riot,
            self.event_epidemic,
            self.event_food_supply,
            self.event_guard_raid,
            self.event_gang_truce
        ]

        if force or random.randint(1, 100) <= 50:
            event = random.choice(events)
            event()
        else:
            print(f"Глобальное событие не произошло (50% шанс)")

    def event_riot(self):
        """Бунт в зоне"""
        msg = create_beautiful_message(
            "🔥 БУНТ В ЗОНЕ!",
            "Зеки подняли бунт! Охрана вводит усиленный режим.\n\n"
            "📢 Всем зекам:\n"
            "• Работа приостановлена на 1 час\n"
            "• Авантюры опаснее на 20%\n"
            "• Шанс попасть в карцер +30%\n\n"
            "⚠️ Событие продлится 2 часа"
        )
        try:
            self.bot.send_message(self.chat_id, msg)
            # TODO: применить эффекты через BuffSystem
        except Exception as e:
            print(f"Ошибка при отправке события riot: {e}")

    def event_epidemic(self):
        """Эпидемия"""
        msg = create_beautiful_message(
            "🤒 ЭПИДЕМИЯ!",
            "В зоне вспышка болезни! Медпункт переполнен.\n\n"
            "⚠️ Всем зекам:\n"
            "• Здоровье восстанавливается на 50% медленнее\n"
            "• Цена лечения +50%\n"
            "• Шанс заразиться при работе +15%\n\n"
            "💡 Рекомендуется лечиться заранее"
        )
        try:
            self.bot.send_message(self.chat_id, msg)
            # TODO: применить эффекты через BuffSystem
        except Exception as e:
            print(f"Ошибка при отправке события epidemic: {e}")

    def event_food_supply(self):
        """Поставка еды"""
        msg = create_beautiful_message(
            "🍖 ПОСТАВКА ЕДЫ!",
            "Привезли свежую поставку продуктов!\n\n"
            "🎁 Всем зекам:\n"
            "• Работа дает +10% сигарет\n"
            "• Здоровье восстанавливается быстрее\n"
            "• Шанс найти еду в инвентаре"
        )
        try:
            self.bot.send_message(self.chat_id, msg)
            # TODO: применить эффекты через BuffSystem
        except Exception as e:
            print(f"Ошибка при отправке события food_supply: {e}")

    def event_guard_raid(self):
        """Рейд охраны"""
        msg = create_beautiful_message(
            "👮 РЕЙД ОХРАНЫ!",
            "Охрана проводит внеплановую проверку!\n\n"
            "⚠️ Всем зекам:\n"
            "• Шанс потерять предметы +25%\n"
            "• Сигареты могут быть конфискованы\n"
            "• Карцер за нарушения +50%\n\n"
            "💡 Спрячь ценности!"
        )
        try:
            self.bot.send_message(self.chat_id, msg)
            # Применяем эффекты
            users = self.db.get_all_users(self.chat_id)
            for user in users:
                if random.randint(1, 100) <= 30:
                    inventory = self.db.get_inventory(user["user_id"], self.chat_id)
                    if inventory:
                        item = random.choice(inventory)
                        self.db.remove_item(user["user_id"], self.chat_id, item["item_key"], 1)
                        try:
                            from utils import get_item_display_name
                            item_display_name = get_item_display_name(item["item_key"])
                            self.bot.send_message(
                                user["user_id"],
                                f"👮 Охрана конфисковала {item_display_name} во время рейда!",
                                reply_markup=main_ikb()
                            )
                        except BaseException:
                            pass
                if random.randint(1, 100) <= 20:
                    loss_percent = random.randint(5, 15)
                    loss = max(1, user["cigarettes"] * loss_percent // 100)
                    new_cigarettes = max(0, user["cigarettes"] - loss)
                    if loss > 0:
                        self.db.update_user(user["user_id"], self.chat_id, cigarettes=new_cigarettes)
                        try:
                            self.bot.send_message(
                                user["user_id"],
                                f"👮 Охрана конфисковала {loss}🚬 во время рейда!",
                                reply_markup=main_ikb()
                            )
                        except BaseException:
                            pass
        except Exception as e:
            print(f"Ошибка при отправке события guard_raid: {e}")

    def event_gang_truce(self):
        """Перемирие банд"""
        msg = create_beautiful_message(
            "🕊️ ПЕРЕМИРИЕ БАНД!",
            "Воры в законе объявили перемирие!\n\n"
        )
        try:
            self.bot.send_message(self.chat_id, msg)
            # TODO: применить бафф для членов банд через BuffSystem
        except Exception as e:
            print(f"Ошибка при отправке события gang_truce: {e}")

    def stop(self):
        """Остановка фоновых задач"""
        self.running = False
