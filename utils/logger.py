"""
Модуль для настройки простого логирования.
"""

import logging
from pathlib import Path
from typing import Optional
import colorlog


class QueueMonitorLogger:
    """Простой логгер для системы мониторинга очереди."""
    
    def __init__(self, 
                 log_dir: str = "logs",
                 log_level: str = "INFO",
                 log_format: Optional[str] = None):
        """
        Инициализация логгера.
        
        Args:
            log_dir: Директория для логов
            log_level: Уровень логирования 
            log_format: Формат логов
        """
        self.log_dir = Path(log_dir)
        self.log_level = getattr(logging, log_level.upper())
        
        # Создаем директорию для логов
        self.log_dir.mkdir(exist_ok=True)
        
        # Формат логов по умолчанию
        if log_format is None:
            log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        self.log_format = log_format
        
        # Цветной формат для консоли
        self.color_format = "%(log_color)s%(asctime)s - %(name)s - %(levelname)s - %(message)s%(reset)s"
        
        self._setup_logging()
        
    def _setup_logging(self) -> None:
        """Настраивает систему логирования."""
        # Получаем root logger
        root_logger = logging.getLogger()
        root_logger.setLevel(self.log_level)
        
        # Очищаем существующие handlers
        for handler in root_logger.handlers[:]:
            root_logger.removeHandler(handler)
            
        # Создаем форматтеры
        file_formatter = logging.Formatter(self.log_format)
        
        try:
            console_formatter = colorlog.ColoredFormatter(
                self.color_format,
                log_colors={
                    'DEBUG': 'cyan',
                    'INFO': 'green', 
                    'WARNING': 'yellow',
                    'ERROR': 'red',
                    'CRITICAL': 'red,bg_white',
                }
            )
        except:
            # Fallback если colorlog недоступен
            console_formatter = file_formatter
        
        # Простой файловый handler
        log_file = self.log_dir / "queue_monitor.log"
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(self.log_level)
        file_handler.setFormatter(file_formatter)
        
        # Консольный handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(self.log_level)
        console_handler.setFormatter(console_formatter)
        
        # Добавляем handlers к root logger
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)
        
        # Создаем специальный logger для нашего приложения
        self.logger = logging.getLogger('queue_monitor')
        self.logger.info("Система логирования инициализирована")
        
    def get_logger(self, name: str) -> logging.Logger:
        """
        Возвращает logger с указанным именем.
        
        Args:
            name: Имя логгера
            
        Returns:
            Настроенный logger
        """
        return logging.getLogger(name)
        
    def set_level(self, level: str) -> None:
        """
        Изменяет уровень логирования во время выполнения.
        
        Args:
            level: Новый уровень логирования
        """
        new_level = getattr(logging, level.upper())
        root_logger = logging.getLogger()
        root_logger.setLevel(new_level)
        
        for handler in root_logger.handlers:
            handler.setLevel(new_level)
            
        self.log_level = new_level
        self.logger.info(f"Уровень логирования изменен на {level}")


def setup_logger(config: dict) -> QueueMonitorLogger:
    """
    Создает и настраивает логгер на основе конфигурации.
    
    Args:
        config: Словарь с конфигурацией логирования
        
    Returns:
        Настроенный экземпляр QueueMonitorLogger
    """
    return QueueMonitorLogger(
        log_level=config.get("level", "INFO"),
        log_format=config.get("log_format")
    )