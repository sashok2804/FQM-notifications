"""
Основной модуль мониторинга очереди.
Объединяет API клиент и менеджер уведомлений для отслеживания новых тикетов.
"""

import time
import logging
import threading
import os
import subprocess
import sys
from datetime import datetime
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass

from .api_client import FQMAPIClient, FQMAPIError, FQMConnectionError
from .notifications import NotificationManager
from .config_manager import ConfigManager

logger = logging.getLogger(__name__)


@dataclass
class TicketState:
    """Состояние тикета для отслеживания изменений."""
    id: int
    number: str
    timestamp: str
    office_id: Optional[int]
    task_id: Optional[int]
    processed: bool = False
    
    @classmethod
    def from_api_ticket(cls, ticket: Dict[str, Any]) -> 'TicketState':
        """Создает TicketState из ответа API."""
        return cls(
            id=ticket.get('id', 0),
            number=ticket.get('number', ''),
            timestamp=ticket.get('timestamp', ''),
            office_id=ticket.get('office_id'),
            task_id=ticket.get('task_id'),
            processed=ticket.get('p', False)
        )


class QueueMonitor:
    """Основной монитор очереди с уведомлениями."""
    
    def __init__(self, 
                 config_manager: ConfigManager,
                 api_client: FQMAPIClient,
                 notification_manager: NotificationManager):
        """
        Инициализация монитора очереди.
        
        Args:
            config_manager: Менеджер конфигурации
            api_client: API клиент
            notification_manager: Менеджер уведомлений
        """
        self.config_manager = config_manager
        self.api_client = api_client
        self.notification_manager = notification_manager
        
        # Состояние мониторинга
        self._known_tickets: Dict[int, TicketState] = {}
        self._is_running = False
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # Простая статистика
        self._stats = {
            "total_checks": 0,
            "new_tickets_found": 0,
            "notifications_sent": 0,
            "last_check": None,
            "start_time": None
        }

        # Процесс локального сервера для React
        self._server_process = None
        
        logger.info("QueueMonitor инициализирован")
        
    def start_monitoring(self) -> None:
        """Запускает мониторинг очереди."""
        if self._is_running:
            logger.warning("Мониторинг уже запущен")
            return
            
        logger.info("Запускаем мониторинг очереди")
        
        # Проверяем подключение к API
        if not self.api_client.health_check():
            raise FQMConnectionError("API недоступен, невозможно запустить мониторинг")

        # Запускаем локальный сервер для React
        self._start_local_server()
            
        self._is_running = True
        self._stop_event.clear()
        self._stats["start_time"] = datetime.now()
        
        # Загружаем начальное состояние
        self._load_initial_state()
        
        # Отправляем уведомление о запуске если настроено
        self._send_startup_notification()
        
        # Запускаем мониторинг в отдельном потоке
        self._monitor_thread = threading.Thread(
            target=self._monitoring_loop,
            name="QueueMonitorThread",
            daemon=True
        )
        self._monitor_thread.start()
        
        logger.info("Мониторинг запущен")
        
    def stop_monitoring(self) -> None:
        """Останавливает мониторинг очереди."""
        if not self._is_running:
            logger.warning("Мониторинг не запущен")
            return
            
        logger.info("Останавливаем мониторинг очереди")
        
        self._is_running = False
        self._stop_event.set()

        # Останавливаем локальный сервер, если он запущен
        if getattr(self, '_server_process', None):
            try:
                self._server_process.terminate()
                # Ждем завершения сервера
                self._server_process.wait(timeout=5)
            except Exception:
                pass
            finally:
                self._server_process = None
        
        # Ждем завершения потока мониторинга
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=10)
            
        logger.info("Мониторинг остановлен")
        
    def _load_initial_state(self) -> None:
        """Загружает начальное состояние очереди."""
        logger.info("Загружаем начальное состояние очереди")
        
        try:
            tickets = self.api_client.get_all_tickets(processed=False)
            
            for ticket_data in tickets:
                ticket_state = TicketState.from_api_ticket(ticket_data)
                self._known_tickets[ticket_state.id] = ticket_state
                
            logger.info(f"Загружено {len(self._known_tickets)} тикетов в начальное состояние")
            
        except FQMAPIError as e:
            logger.error(f"Ошибка загрузки начального состояния: {e}")
            raise

    def _start_local_server(self) -> None:
        """
        Запускает простой HTTP сервер для размещения собранного React приложения.

        Сервер будет запущен на порту 8000 и будет обслуживать каталог с билдом React.
        Путь к директории сборки определяется автоматически:
        1. Пытаемся использовать директорию 'build' в корне проекта (на уровень выше этого файла).
        2. Если не найдено, используем директорию 'build' в текущем рабочем каталоге.

        Если директория не найдена, сервер не запускается.
        """
        # Проверяем, не запущен ли сервер уже
        if getattr(self, '_server_process', None):
            return

        try:
            # Находим директорию проекта (две папки вверх от этого файла)
            # __file__ указывает на monitor.py; переходим на уровень выше, затем снова
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
            # Предполагаем что сборка React находится в 'build' относительно base_dir
            build_dir = os.path.join(base_dir, 'build')
            # Если директория не существует, пробуем относительный путь 'build' от текущей рабочей директории
            if not os.path.isdir(build_dir):
                alt_dir = os.path.join(os.getcwd(), 'build')
                if os.path.isdir(alt_dir):
                    build_dir = alt_dir
                else:
                    logger.warning(f"Папка сборки React не найдена: {build_dir}")
                    return

            # Запускаем http.server на порту 8000
            self._server_process = subprocess.Popen([
                sys.executable,
                '-m', 'http.server', '8000'
            ], cwd=build_dir)
            logger.info("Локальный сервер React запущен на http://localhost:8000")

        except Exception as e:
            logger.error(f"Ошибка запуска локального сервера: {e}")
            self._server_process = None
            
    def _send_startup_notification(self) -> None:
        """Отправляет уведомление о запуске системы."""
        monitoring_config = self.config_manager.get_monitoring_config()
        
        if not monitoring_config.get("initial_notification", True):
            return
            
        total_tickets = len(self._known_tickets)
        
        if total_tickets == 0:
            message = "Система мониторинга очереди запущена.\nОчередь пуста."
        else:
            message = f"Система мониторинга очереди запущена.\nВ очереди: {total_tickets} тикетов."
            
        self.notification_manager.send_status_notification(
            title="🚀 Мониторинг очереди запущен",
            message=message,
            priority="low"
        )

        # Отправляем дополнительное уведомление со ссылкой на локальный сервер для редактирования конфигурации
        try:
            # Делаем небольшую паузу, чтобы сервер успел запуститься
            time.sleep(1)
            self.notification_manager.send_status_notification(
                title="🌐 Доступ к редактору конфигурации",
                message="Редактировать конфигурацию можно по следующей ссылке: http://localhost:8000",
                priority="low"
            )
        except Exception as e:
            logger.error(f"Ошибка отправки уведомления с ссылкой на сервер: {e}")
        
    def _monitoring_loop(self) -> None:
        """Основной цикл мониторинга."""
        monitoring_config = self.config_manager.get_monitoring_config()
        check_interval = monitoring_config.get("check_interval", 60)
        
        logger.info(f"Запущен цикл мониторинга с интервалом {check_interval} секунд")
        
        while self._is_running and not self._stop_event.is_set():
            try:
                self._check_for_new_tickets()
                
                # Проверяем, изменилась ли конфигурация уведомлений
                if self.config_manager.reload_user_config_if_changed():
                    self._reload_notification_config()
                    
            except Exception as e:
                logger.error(f"Ошибка в цикле мониторинга: {e}")
                
                # При серьезных ошибках отправляем уведомление
                if isinstance(e, FQMConnectionError):
                    self.notification_manager.send_status_notification(
                        title="⚠️ Ошибка подключения к API",
                        message=f"Потеряно соединение с сервером очереди: {e}",
                        priority="high"
                    )
                    
            # Ждем до следующей проверки
            self._stop_event.wait(timeout=check_interval)
            
        logger.info("Цикл мониторинга завершен")
        
    def _check_for_new_tickets(self) -> None:
        """Проверяет наличие новых тикетов."""
        self._stats["total_checks"] += 1
        self._stats["last_check"] = datetime.now()
        
        logger.debug("Проверяем новые тикеты")
        
        try:
            # Получаем текущие тикеты
            current_tickets = self.api_client.get_all_tickets(processed=False)
            current_ticket_ids = set()
            
            # Обрабатываем каждый тикет
            for ticket_data in current_tickets:
                ticket_state = TicketState.from_api_ticket(ticket_data)
                current_ticket_ids.add(ticket_state.id)
                
                # Проверяем, это новый тикет?
                if ticket_state.id not in self._known_tickets:
                    self._handle_new_ticket(ticket_data, current_tickets)
                    self._known_tickets[ticket_state.id] = ticket_state
                    
            # Удаляем тикеты, которые больше не существуют (обработаны или удалены)
            removed_ticket_ids = set(self._known_tickets.keys()) - current_ticket_ids
            for ticket_id in removed_ticket_ids:
                removed_ticket = self._known_tickets.pop(ticket_id)
                logger.debug(f"Тикет {removed_ticket.number} удален из мониторинга")
                
        except FQMAPIError as e:
            logger.warning(f"Ошибка при проверке тикетов: {e}")
            raise
            
    def _handle_new_ticket(self, ticket_data: Dict[str, Any], all_tickets: List[Dict[str, Any]]) -> None:
        """
        Обрабатывает новый тикет.
        
        Args:
            ticket_data: Данные нового тикета
            all_tickets: Список всех текущих тикетов
        """
        self._stats["new_tickets_found"] += 1
        
        ticket_number = ticket_data.get('number', 'unknown')
        office_id = ticket_data.get('office_id')
        task_id = ticket_data.get('task_id')
        
        logger.info(f"Найден новый тикет: {ticket_number} (офис: {office_id}, задача: {task_id})")
        
        # Вычисляем статистику очереди для этого офиса/задачи
        queue_count = self._calculate_queue_count(ticket_data, all_tickets)
        total_tickets = len(all_tickets)
        
        # Отправляем уведомления
        self.notification_manager.send_notification(
            ticket=ticket_data,
            queue_count=queue_count,
            total_tickets=total_tickets
        )
        
        self._stats["notifications_sent"] += 1
        
    def _calculate_queue_count(self, 
                              ticket_data: Dict[str, Any], 
                              all_tickets: List[Dict[str, Any]]) -> int:
        """
        Вычисляет количество людей в очереди для конкретного офиса/задачи.
        
        Args:
            ticket_data: Данные тикета
            all_tickets: Все тикеты (уже только со статусом "Waiting")
            
        Returns:
            Количество людей в очереди
        """
        office_id = ticket_data.get('office_id')
        task_id = ticket_data.get('task_id')
        
        # Считаем тикеты с тем же office_id и task_id
        queue_count = 0
        for ticket in all_tickets:
            if (ticket.get('office_id') == office_id and 
                ticket.get('task_id') == task_id):
                queue_count += 1
                
        return queue_count
        
    def _reload_notification_config(self) -> None:
        """Перезагружает конфигурацию уведомлений."""
        logger.info("Перезагружаем конфигурацию уведомлений")
        
        try:
            user_config = self.config_manager.load_user_config()
            global_settings = self.config_manager.get_notifications_settings()
            
            self.notification_manager.reload_config(user_config, global_settings)
            
            # Отправляем уведомление об обновлении конфигурации
            self.notification_manager.send_status_notification(
                title="🔄 Конфигурация обновлена",
                message="Настройки уведомлений перезагружены",
                priority="low"
            )
            
        except Exception as e:
            logger.error(f"Ошибка перезагрузки конфигурации уведомлений: {e}")
            
    def get_status(self) -> Dict[str, Any]:
        """Возвращает текущий статус монитора."""
        uptime = 0
        if self._stats["start_time"]:
            uptime = (datetime.now() - self._stats["start_time"]).total_seconds()
            
        return {
            "is_running": self._is_running,
            "known_tickets_count": len(self._known_tickets),
            "api_status": self.api_client.health_check(),
            "notification_status": self.notification_manager.get_status(),
            "config_editable": self.config_manager.is_user_config_editable(),
            "uptime_seconds": uptime,
            "stats": self._stats.copy()
        }
        
    def get_current_queue_info(self) -> Dict[str, Any]:
        """Возвращает информацию о текущем состоянии очереди."""
        try:
            # Получаем только ожидающие тикеты (status="Waiting")
            waiting_tickets = self.api_client.get_all_tickets(processed=False)
            tasks = self.api_client.get_all_tasks()
            
            # Группируем по офисам и задачам
            office_queues = {}
            task_queues = {}
            
            for ticket in waiting_tickets:
                office_id = ticket.get('office_id')
                task_id = ticket.get('task_id')
                
                if office_id is not None:
                    if office_id not in office_queues:
                        office_queues[office_id] = []
                    office_queues[office_id].append(ticket)
                    
                if task_id is not None:
                    if task_id not in task_queues:
                        task_queues[task_id] = []
                    task_queues[task_id].append(ticket)
                    
            # Создаем карту задач для удобства
            tasks_map = {task.get('id'): task.get('name', f'Task {task.get("id")}') 
                        for task in tasks}
            
            return {
                "total_tickets": len(waiting_tickets),
                "total_tasks": len(tasks),
                "office_queues": {
                    office_id: {
                        "count": len(queue),
                        "tickets": [t.get('number') for t in queue[:5]]  # Первые 5 номеров
                    } 
                    for office_id, queue in office_queues.items()
                },
                "task_queues": {
                    task_id: {
                        "count": len(queue),
                        "task_name": tasks_map.get(task_id, f"Task {task_id}"),
                        "tickets": [t.get('number') for t in queue[:5]]
                    }
                    for task_id, queue in task_queues.items()
                },
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Ошибка получения информации об очереди: {e}")
            return {
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            }
            
    def force_check(self) -> Dict[str, Any]:
        """
        Принудительно выполняет проверку новых тикетов.
        
        Returns:
            Результат проверки
        """
        logger.info("Принудительная проверка новых тикетов")
        
        try:
            old_count = self._stats["new_tickets_found"]
            self._check_for_new_tickets()
            new_count = self._stats["new_tickets_found"]
            
            found_tickets = new_count - old_count
            
            return {
                "success": True,
                "new_tickets_found": found_tickets,
                "total_tickets": len(self._known_tickets),
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Ошибка принудительной проверки: {e}")
            return {
                "success": False,
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            }


def create_queue_monitor(config_manager: ConfigManager) -> QueueMonitor:
    """
    Создает и настраивает QueueMonitor.
    
    Args:
        config_manager: Менеджер конфигурации
        
    Returns:
        Настроенный экземпляр QueueMonitor
    """
    # Создаем API клиент
    from .api_client import create_api_client
    api_config = config_manager.get_api_config()
    api_client = create_api_client(api_config)
    
    # Создаем менеджер уведомлений
    from .notifications import create_notification_manager
    user_config = config_manager.load_user_config()
    global_settings = config_manager.get_notifications_settings()
    notification_manager = create_notification_manager(user_config, global_settings)
    
    # Создаем монитор
    return QueueMonitor(config_manager, api_client, notification_manager)
