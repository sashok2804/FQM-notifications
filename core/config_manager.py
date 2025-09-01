"""
Модуль для управления конфигурационными файлами.
Обеспечивает загрузку и горячую перезагрузку настроек.
Поддерживает разделение на административные и пользовательские конфиги.
"""

import yaml
from typing import Dict, Any, Optional, List
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class ConfigManager:
    """Менеджер конфигурационных файлов с горячей перезагрузкой."""
    
    def __init__(self, config_dir: str = "config"):
        """
        Инициализация менеджера конфигурации.
        
        Args:
            config_dir: Путь к директории с конфигурационными файлами
        """
        self.config_dir = Path(config_dir)
        self.admin_config_path = self.config_dir / "admin_config.yaml"
        self.user_config_path = self.config_dir / "../build/user_config.yaml"
        
        self._admin_config: Optional[Dict[str, Any]] = None
        self._user_config: Optional[Dict[str, Any]] = None
        self._config_timestamps: Dict[str, float] = {}
        
        # Создаем директорию конфигов если не существует
        self.config_dir.mkdir(exist_ok=True)
            
    def load_admin_config(self, force_reload: bool = False) -> Dict[str, Any]:
        """
        Загружает административный конфигурационный файл.
        
        Args:
            force_reload: Принудительная перезагрузка даже если файл не изменялся
            
        Returns:
            Словарь с конфигурацией
        """
        if not self.admin_config_path.exists():
            raise FileNotFoundError(f"Административный конфиг не найден: {self.admin_config_path}")
            
        # Проверяем, изменился ли файл
        current_mtime = self.admin_config_path.stat().st_mtime
        if (not force_reload and 
            self._admin_config is not None and 
            self._config_timestamps.get('admin') == current_mtime):
            return self._admin_config
            
        logger.info(f"Загружаем административный конфиг: {self.admin_config_path}")
        
        try:
            with open(self.admin_config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                
            self._admin_config = config
            self._config_timestamps['admin'] = current_mtime
            
            logger.info("Административный конфиг успешно загружен")
            return config
            
        except Exception as e:
            logger.error(f"Ошибка загрузки административного конфига: {e}")
            raise
            
    def load_user_config(self, force_reload: bool = False) -> Dict[str, Any]:
        """
        Загружает пользовательский конфигурационный файл.
        
        Args:
            force_reload: Принудительная перезагрузка
            
        Returns:
            Словарь с конфигурацией уведомлений
        """
        if not self.user_config_path.exists():
            raise FileNotFoundError(f"Пользовательский конфиг не найден: {self.user_config_path}")
            
        current_mtime = self.user_config_path.stat().st_mtime
        if (not force_reload and 
            self._user_config is not None and 
            self._config_timestamps.get('user') == current_mtime):
            return self._user_config
            
        logger.info(f"Загружаем пользовательский конфиг: {self.user_config_path}")
        
        try:
            with open(self.user_config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                
            self._user_config = config
            self._config_timestamps['user'] = current_mtime
            
            logger.info("Пользовательский конфиг успешно загружен")
            return config
            
        except Exception as e:
            logger.error(f"Ошибка загрузки пользовательского конфига: {e}")
            raise
            
    def reload_user_config_if_changed(self) -> bool:
        """
        Проверяет и перезагружает пользовательский конфиг если он изменился.
        
        Returns:
            True если конфиг был перезагружен
        """
        if not self.user_config_path.exists():
            return False
            
        current_mtime = self.user_config_path.stat().st_mtime
        stored_mtime = self._config_timestamps.get('user', 0)
        
        if current_mtime > stored_mtime:
            try:
                self.load_user_config(force_reload=True)
                logger.info("Пользовательский конфиг автоматически перезагружен")
                return True
            except Exception as e:
                logger.error(f"Ошибка автоперезагрузки пользовательского конфига: {e}")
                return False
        return False
        
    def validate_config_files(self) -> List[str]:
        """
        Валидирует все конфигурационные файлы.
        
        Returns:
            Список ошибок валидации (пустой если все ОК)
        """
        errors = []
        
        try:
            admin_config = self.load_admin_config(force_reload=True)
            
            # Базовая валидация админ конфига
            if 'api' not in admin_config:
                errors.append("Административный конфиг: отсутствует раздел 'api'")
            else:
                api_config = admin_config['api']
                if not api_config.get('base_url'):
                    errors.append("Административный конфиг: не указан base_url")
                if not api_config.get('api_key'):
                    errors.append("Административный конфиг: не указан api_key")
                    
        except Exception as e:
            errors.append(f"Административный конфиг: {str(e)}")
            
        try:
            user_config = self.load_user_config(force_reload=True)
            
            # Базовая проверка структуры пользовательского конфига
            if 'notification_rules' not in user_config:
                errors.append("Пользовательский конфиг: отсутствует раздел notification_rules")
                
            if 'notifications' not in user_config:
                errors.append("Пользовательский конфиг: отсутствует раздел notifications")
                
        except Exception as e:
            errors.append(f"Пользовательский конфиг: {str(e)}")
            
        return errors
    
    def is_user_config_editable(self) -> bool:
        """Проверяет, разрешено ли редактирование пользовательского конфига."""
        try:
            admin_config = self.load_admin_config()
            return admin_config.get("security", {}).get("allow_user_config_edit", True)
        except:
            return True  # По умолчанию разрешаем
        
    def get_api_config(self) -> Dict[str, Any]:
        """Возвращает конфигурацию API."""
        config = self.load_admin_config()
        return config["api"]
        
    def get_monitoring_config(self) -> Dict[str, Any]:
        """Возвращает конфигурацию мониторинга."""
        admin_config = self.load_admin_config()
        user_config = self.load_user_config()
        
        # Объединяем настройки из обоих конфигов
        monitoring_config = admin_config["monitoring"].copy()
        monitoring_config["initial_notification"] = user_config.get("notifications", {}).get("initial_notification", True)
        
        return monitoring_config
        
    def get_notifications_settings(self) -> Dict[str, Any]:
        """Возвращает настройки уведомлений из пользовательского конфига."""
        config = self.load_user_config()
        return config["notifications"]
        
    def get_logging_config(self) -> Dict[str, Any]:
        """Возвращает конфигурацию логирования."""
        config = self.load_admin_config()
        return config["logging"]
        
    def get_enabled_notification_rules(self) -> List[Dict[str, Any]]:
        """Возвращает список включенных правил уведомлений."""
        config = self.load_user_config()
        return [rule for rule in config["notification_rules"] if rule.get("enabled", False)]
        
    def get_template_settings(self) -> Dict[str, Any]:
        """Возвращает настройки шаблонов."""
        config = self.load_user_config()
        return config.get("template_settings", {})
        
    def get_priority_settings(self) -> Dict[str, Any]:
        """Возвращает настройки приоритетов."""
        config = self.load_user_config()
        return config.get("priority_settings", {})
        
    def get_spam_protection_settings(self) -> Dict[str, Any]:
        """Возвращает настройки защиты от спама."""
        config = self.load_user_config()
        return config.get("spam_protection", {})