"""
Менеджер уведомлений для отправки desktop и звуковых уведомлений.
Поддерживает шаблоны сообщений и фильтрацию по office_id/task_id.
"""

import os
import time
import logging
import threading
from datetime import datetime
from typing import Dict, List, Any, Optional
from pathlib import Path

# Попытка импорта библиотек для уведомлений
try:
    from plyer import notification
    PLYER_AVAILABLE = True
except ImportError:
    PLYER_AVAILABLE = False
    
try:
    import pygame
    PYGAME_AVAILABLE = True
except ImportError:
    try:
        from playsound import playsound
        PLAYSOUND_AVAILABLE = True
        PYGAME_AVAILABLE = False
    except ImportError:
        PYGAME_AVAILABLE = False
        PLAYSOUND_AVAILABLE = False

logger = logging.getLogger(__name__)


class NotificationManager:
    """Менеджер для отправки уведомлений различных типов."""
    
    def __init__(self, 
                 user_config: Dict[str, Any],
                 global_settings: Dict[str, Any]):
        """
        Инициализация менеджера уведомлений.
        
        Args:
            user_config: Пользовательская конфигурация уведомлений
            global_settings: Глобальные настройки уведомлений
        """
        self.user_config = user_config
        self.global_settings = global_settings
        
        # Настройки шаблонов
        self.template_settings = user_config.get("template_settings", {})
        
        # Настройки приоритетов
        self.priority_settings = user_config.get("priority_settings", {})
        
        # Защита от спама
        self.spam_protection = user_config.get("spam_protection", {})
        self._last_notifications = {}  # office_id -> timestamp
        self._notification_count = []  # список timestamps за последнюю минуту
        
        # Инициализация звуковой системы
        self._init_sound_system()
        
        logger.info(f"NotificationManager инициализирован")
        
    def _init_sound_system(self) -> None:
        """Инициализирует звуковую систему."""
        if not self.global_settings.get("sound", {}).get("enabled", False):
            self.sound_backend = None
            logger.info("Звуковые уведомления отключены в конфигурации")
            return
            
        if PYGAME_AVAILABLE:
            try:
                pygame.mixer.init()
                self.sound_backend = "pygame"
                logger.info("Звуковая система инициализирована (pygame)")
                return
            except Exception as e:
                logger.warning(f"Не удалось инициализировать pygame: {e}")
                
        if PLAYSOUND_AVAILABLE:
            self.sound_backend = "playsound"
            logger.info("Звуковая система инициализирована (playsound)")
            return
            
        self.sound_backend = None
        logger.warning("Звуковые уведомления недоступны")
        
    def should_notify(self, ticket: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Определяет, нужно ли отправлять уведомления для данного тикета.
        
        Args:
            ticket: Данные тикета
            
        Returns:
            Список правил уведомлений, которые должны сработать
        """
        matching_rules = []
        
        ticket_office_id = ticket.get("office_id")
        ticket_task_id = ticket.get("task_id")
        
        for rule in self.user_config.get("notification_rules", []):
            if not rule.get("enabled", False):
                continue
                
            rule_office_id = rule.get("office_id")
            rule_task_id = rule.get("task_id")
            
            # Проверяем соответствие office_id
            office_match = (rule_office_id is None or 
                          rule_office_id == ticket_office_id)
            
            # Проверяем соответствие task_id
            task_match = False
            if rule_task_id is None:
                task_match = True
            elif isinstance(rule_task_id, list):
                task_match = ticket_task_id in rule_task_id
            else:
                task_match = rule_task_id == ticket_task_id
                
            if office_match and task_match:
                matching_rules.append(rule)
                
        return matching_rules
        
    def _check_spam_protection(self, office_id: Optional[int]) -> bool:
        """
        Проверяет защиту от спама уведомлений.
        
        Args:
            office_id: ID офиса
            
        Returns:
            True если уведомление можно отправить
        """
        current_time = time.time()
        
        # Проверяем минимальный интервал для офиса
        if office_id is not None:
            min_interval = self.spam_protection.get("min_interval_per_office", 30)
            last_notification = self._last_notifications.get(office_id, 0)
            
            if current_time - last_notification < min_interval:
                logger.debug(f"Пропускаем уведомление для офиса {office_id} из-за spam protection")
                return False
                
        # Проверяем максимальное количество уведомлений в минуту
        max_per_minute = self.spam_protection.get("max_notifications_per_minute", 10)
        cutoff_time = current_time - 60  # минута назад
        
        # Удаляем старые записи
        self._notification_count = [t for t in self._notification_count if t > cutoff_time]
        
        if len(self._notification_count) >= max_per_minute:
            logger.warning("Превышен лимит уведомлений в минуту")
            return False
            
        return True
        
    def _format_message(self, template: str, ticket: Dict[str, Any], **kwargs) -> str:
        """
        Форматирует сообщение по шаблону.
        
        Args:
            template: Шаблон сообщения
            ticket: Данные тикета
            **kwargs: Дополнительные переменные
            
        Returns:
            Отформатированное сообщение
        """
        # Базовые переменные из тикета
        variables = {
            "ticket_id": ticket.get("id", ""),
            "ticket_number": ticket.get("number", ""),
            "office_id": ticket.get("office_id", ""),
            "task_id": ticket.get("task_id", "")
        }
        
        # Обработка времени
        timestamp_str = ticket.get("timestamp", "")
        if timestamp_str:
            try:
                # Предполагаем ISO формат времени
                dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                
                time_format = self.template_settings.get("time_format", "%H:%M:%S")
                date_format = self.template_settings.get("date_format", "%d.%m.%Y")
                timestamp_format = self.template_settings.get("timestamp_format", "%d.%m.%Y %H:%M:%S")
                
                variables.update({
                    "time": dt.strftime(time_format),
                    "date": dt.strftime(date_format),
                    "timestamp": dt.strftime(timestamp_format)
                })
            except Exception as e:
                logger.warning(f"Ошибка парсинга времени {timestamp_str}: {e}")
                variables.update({
                    "time": timestamp_str,
                    "date": timestamp_str, 
                    "timestamp": timestamp_str
                })
        
        # Добавляем дополнительные переменные
        variables.update(kwargs)
        
        try:
            return template.format(**variables)
        except KeyError as e:
            logger.warning(f"Неизвестная переменная в шаблоне: {e}")
            return template
        except Exception as e:
            logger.error(f"Ошибка форматирования шаблона: {e}")
            return template
    
    def _send_desktop_notification(self, 
                                 title: str, 
                                 message: str, 
                                 priority: str = "normal") -> None:
        """
        Отправляет desktop уведомление.
        
        Args:
            title: Заголовок уведомления
            message: Текст сообщения
            priority: Приоритет уведомления
        """
        if not self.global_settings.get("desktop", {}).get("enabled", True):
            return
            
        try:
            # Получаем настройки приоритета
            priority_config = self.priority_settings.get(priority, {})
            duration = priority_config.get("desktop_duration", 
                      self.global_settings.get("desktop", {}).get("duration", 5000))
            
            # Ограничиваем длину сообщения для лучшего отображения
            if len(message) > 300:
                message = message[:297] + "..."
                
            # Убеждаемся что все параметры строки
            title = str(title)
            message = str(message)
            timeout_seconds = int(duration / 1000)
            
            # Пробуем отправить через plyer
            if PLYER_AVAILABLE:
                notification.notify(
                    title=title,
                    message=message,
                    timeout=timeout_seconds,
                    app_name="Queue Monitor"
                )
                logger.debug(f"Desktop уведомление отправлено через plyer: {title}")
                return
                
            # Fallback на системные команды
            import subprocess
            cmd = [
                "notify-send",
                "--app-name=Queue Monitor",
                f"--expire-time={duration}",
                title,
                message
            ]
            
            subprocess.run(cmd, check=True, timeout=10, capture_output=True)
            logger.debug(f"Desktop уведомление отправлено через notify-send: {title}")
                
        except Exception as e:
            logger.error(f"Ошибка отправки desktop уведомления: {e}")
            # Последний fallback - консольный вывод
            print(f"🔔 {title}: {message}")
            
    def _play_sound(self, sound_path: Optional[str] = None, volume: float = 0.8) -> None:
        """
        Воспроизводит звук уведомления.
        
        Args:
            sound_path: Путь к звуковому файлу (если None, использует системный)
            volume: Громкость (0.0 - 1.0)
        """
        if not self.sound_backend:
            return
            
        def play_in_thread():
            try:
                if self.sound_backend == "pygame":
                    if sound_path and Path(sound_path).exists():
                        pygame.mixer.music.load(sound_path)
                        pygame.mixer.music.set_volume(volume)
                        pygame.mixer.music.play()
                    else:
                        self._play_system_sound()
                        
                elif self.sound_backend == "playsound":
                    if sound_path and Path(sound_path).exists():
                        playsound(sound_path)
                    else:
                        self._play_system_sound()
                        
            except Exception as e:
                logger.error(f"Ошибка воспроизведения звука: {e}")
                
        # Воспроизводим звук в отдельном потоке, чтобы не блокировать основной
        threading.Thread(target=play_in_thread, daemon=True).start()
        
    def _play_system_sound(self) -> None:
        """Воспроизводит системный звук уведомления."""
        import subprocess
        try:
            # Попытка через различные системные команды
            commands = [
                ["paplay", "/usr/share/sounds/freedesktop/stereo/bell.oga"],
                ["aplay", "/usr/share/sounds/alsa/Front_Left.wav"],
                ["speaker-test", "-t", "sine", "-f", "1000", "-l", "1"]
            ]
            
            for cmd in commands:
                try:
                    subprocess.run(cmd, timeout=3, capture_output=True)
                    break
                except:
                    continue
                    
        except:
            pass  # Тихо игнорируем если ничего не работает
                
    def send_notification(self, 
                         ticket: Dict[str, Any],
                         queue_count: int = 0,
                         total_tickets: int = 0) -> None:
        """
        Отправляет уведомления для тикета согласно правилам.
        
        Args:
            ticket: Данные тикета
            queue_count: Количество людей в очереди для данного офиса/задачи
            total_tickets: Общее количество тикетов в системе
        """
        office_id = ticket.get("office_id")
        
        # Проверяем защиту от спама
        if not self._check_spam_protection(office_id):
            return
            
        # Получаем правила для этого тикета
        matching_rules = self.should_notify(ticket)
        
        if not matching_rules:
            logger.debug(f"Нет правил уведомлений для тикета {ticket.get('number')}")
            return
            
        # Дополнительные переменные для шаблонов
        template_vars = {
            "queue_count": queue_count,
            "total_tickets": total_tickets
        }
        
        # Отправляем уведомления для каждого правила
        for rule in matching_rules:
            self._send_rule_notification(ticket, rule, template_vars)
            
        # Обновляем статистику spam protection
        current_time = time.time()
        if office_id is not None:
            self._last_notifications[office_id] = current_time
        self._notification_count.append(current_time)
        
    def _send_rule_notification(self, 
                               ticket: Dict[str, Any],
                               rule: Dict[str, Any],
                               template_vars: Dict[str, Any]) -> None:
        """Отправляет уведомление согласно конкретному правилу."""
        priority = rule.get("priority", "normal")
        title = self._format_message(rule["title_template"], ticket, **template_vars)
        message = self._format_message(rule["message_template"], ticket, **template_vars)
        
        logger.info(f"Отправляем уведомление '{rule['name']}' для тикета {ticket.get('number')}")
        
        # Desktop уведомление
        if rule.get("desktop_enabled", True):
            self._send_desktop_notification(title, message, priority)
            
        # Звуковое уведомление
        if rule.get("sound_enabled", True):
            sound_settings = self.global_settings.get("sound", {})
            
            if sound_settings.get("system_sound", True):
                sound_path = None
            else:
                sound_path = sound_settings.get("custom_sound_path")
                
            volume = sound_settings.get("volume", 0.8)
            
            # Повторяем звук согласно приоритету
            priority_config = self.priority_settings.get(priority, {})
            repeat_count = priority_config.get("sound_repeat", 1)
            
            for _ in range(repeat_count):
                self._play_sound(sound_path, volume)
                if repeat_count > 1:
                    time.sleep(0.5)  # Пауза между повторами
                    
    def send_status_notification(self, 
                                title: str,
                                message: str,
                                priority: str = "low") -> None:
        """
        Отправляет статусное уведомление (например, при запуске системы).
        
        Args:
            title: Заголовок
            message: Сообщение
            priority: Приоритет
        """
        logger.info(f"Отправляем статусное уведомление: {title}")
        
        if self.global_settings.get("desktop", {}).get("enabled", True):
            self._send_desktop_notification(title, message, priority)
            
    def reload_config(self, 
                     user_config: Dict[str, Any],
                     global_settings: Dict[str, Any]) -> None:
        """
        Перезагружает конфигурацию уведомлений.
        """
        logger.info("Перезагружаем конфигурацию уведомлений")
        
        self.user_config = user_config
        self.global_settings = global_settings
        self.template_settings = user_config.get("template_settings", {})
        self.priority_settings = user_config.get("priority_settings", {})
        self.spam_protection = user_config.get("spam_protection", {})
        
        # Переинициализируем звуковую систему если настройки изменились
        self._init_sound_system()
        
    def get_status(self) -> Dict[str, Any]:
        """Возвращает статус менеджера уведомлений."""
        return {
            "desktop_available": PLYER_AVAILABLE or os.environ.get("DISPLAY"),
            "sound_backend": getattr(self, 'sound_backend', None),
            "enabled_rules_count": len([r for r in self.user_config.get("notification_rules", []) 
                                      if r.get("enabled", False)]),
            "spam_protection_active": bool(self.spam_protection),
            "recent_notifications": len(self._notification_count)
        }


def create_notification_manager(user_config: Dict[str, Any],
                              global_settings: Dict[str, Any]) -> NotificationManager:
    """
    Создает экземпляр NotificationManager.
    """
    return NotificationManager(user_config, global_settings)