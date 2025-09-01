# queue_monitor/__init__.py
"""
Система мониторинга очереди университета.

Обеспечивает автоматическое отслеживание новых тикетов в системе электронной очереди
и отправку настраиваемых уведомлений сотрудникам.
"""

__version__ = "1.0.0"
__author__ = "University IT Department"
__description__ = "Queue monitoring system with configurable notifications"

# Основные компоненты системы
from .core.config_manager import ConfigManager
from .core.api_client import FQMAPIClient, create_api_client
from .core.notifications import NotificationManager, create_notification_manager
from .core.monitor import QueueMonitor, create_queue_monitor
from .utils.logger import setup_logger

__all__ = [
    'ConfigManager',
    'FQMAPIClient', 
    'create_api_client',
    'NotificationManager',
    'create_notification_manager', 
    'QueueMonitor',
    'create_queue_monitor',
    'setup_logger'
]