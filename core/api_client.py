"""
API клиент для работы с FQM (Free Queue Manager) API.
Обеспечивает подключение к системе электронной очереди с обработкой ошибок.
"""

import requests
import time
import logging
from typing import Dict, List, Any, Optional
from urllib.parse import urljoin

logger = logging.getLogger(__name__)


class FQMAPIError(Exception):
    """Базовое исключение для ошибок API."""
    pass


class FQMConnectionError(FQMAPIError):
    """Ошибка подключения к API."""
    pass


class FQMAuthenticationError(FQMAPIError):
    """Ошибка аутентификации."""
    pass


class FQMAPIClient:
    """Клиент для работы с FQM API."""
    
    def __init__(self, 
                 base_url: str,
                 api_key: str,
                 timeout: int = 30,
                 retry_attempts: int = 3,
                 retry_delay: int = 5):
        """
        Инициализация API клиента.
        
        Args:
            base_url: Базовый URL сервера (без /api/v1)
            api_key: API ключ для авторизации
            timeout: Таймаут запросов в секундах
            retry_attempts: Количество попыток при ошибке
            retry_delay: Задержка между попытками в секундах
        """
        self.base_url = base_url.rstrip('/')
        self.api_url = f"{self.base_url}/api/v1"
        self.api_key = api_key
        self.timeout = timeout
        self.retry_attempts = retry_attempts
        self.retry_delay = retry_delay
        
        # Простая настройка сессии
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json"
        })
        
        logger.info(f"FQM API клиент инициализирован для {self.api_url}")
        
    def _make_request(self, method: str, endpoint: str, params: Optional[Dict] = None) -> requests.Response:
        """
        Выполняет HTTP запрос с простой retry логикой.
        
        Args:
            method: HTTP метод (GET, POST, PUT, DELETE)
            endpoint: Конечная точка API (без /api/v1)
            params: URL параметры
            
        Returns:
            Ответ сервера
            
        Raises:
            FQMConnectionError: При проблемах с соединением
            FQMAuthenticationError: При ошибках авторизации
            FQMAPIError: При других ошибках API
        """
        url = urljoin(self.api_url + "/", endpoint.lstrip("/"))
        
        for attempt in range(self.retry_attempts):
            try:
                response = self.session.request(
                    method=method,
                    url=url,
                    params=params,
                    timeout=self.timeout
                )
                
                # Обработка ошибок
                if response.status_code == 401:
                    raise FQMAuthenticationError("Неверный API ключ")
                elif response.status_code == 403:
                    raise FQMAuthenticationError("Доступ запрещен")
                elif response.status_code == 404:
                    raise FQMAPIError(f"Эндпоинт не найден: {endpoint}")
                elif response.status_code >= 400:
                    raise FQMAPIError(f"Ошибка API: {response.status_code}")
                    
                response.raise_for_status()
                return response
                
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
                if attempt < self.retry_attempts - 1:
                    logger.warning(f"Попытка {attempt + 1} неудачна, повторяем через {self.retry_delay}с")
                    time.sleep(self.retry_delay)
                    continue
                raise FQMConnectionError(f"Не удалось подключиться к API: {e}")
                
            except requests.exceptions.RequestException as e:
                raise FQMAPIError(f"Ошибка запроса: {e}")
    
    def health_check(self) -> bool:
        """Проверяет доступность API."""
        try:
            self._make_request("GET", "/tasks/", params={"chunk": "1"})
            return True
        except Exception as e:
            logger.warning(f"API недоступен: {e}")
            return False
    
    def get_tickets(self, chunk: int = 1, processed: bool = False) -> List[Dict[str, Any]]:
        """
        Получает список тикетов.
        
        Args:
            chunk: Номер чанка (страницы) для пагинации
            processed: Получать только обработанные тикеты
            
        Returns:
            Список тикетов
        """
        params = {"chunk": str(chunk)}
        response = self._make_request("GET", "/tickets/", params=params)
        tickets = response.json()
        
        # Простая фильтрация
        if processed:
            filtered = [t for t in tickets if t.get('status') == 'Processed']
        else:
            filtered = [t for t in tickets if t.get('status') == 'Waiting']
            
        logger.debug(f"Получено {len(filtered)} тикетов (chunk={chunk}, processed={processed})")
        return filtered
                    
    def get_all_tickets(self, processed: bool = False) -> List[Dict[str, Any]]:
        """
        Получает все тикеты, используя пагинацию.
        
        Args:
            processed: Получать только обработанные тикеты
            
        Returns:
            Список всех тикетов
        """
        all_tickets = []
        chunk = 1
        
        while chunk <= 100:  # Ограничение для безопасности
            try:
                tickets = self.get_tickets(chunk=chunk, processed=processed)
                if not tickets:
                    break
                    
                all_tickets.extend(tickets)
                chunk += 1
                    
            except FQMAPIError:
                break
                
        logger.info(f"Получено всего {len(all_tickets)} тикетов (processed={processed})")
        return all_tickets
        
    def get_ticket(self, ticket_id: int) -> Dict[str, Any]:
        """
        Получает информацию о конкретном тикете.
        
        Args:
            ticket_id: ID тикета
            
        Returns:
            Информация о тикете
        """
        response = self._make_request("GET", f"/tickets/{ticket_id}")
        return response.json()
        
    def get_tasks(self, chunk: int = 1) -> List[Dict[str, Any]]:
        """
        Получает список задач (услуг).
        
        Args:
            chunk: Номер чанка для пагинации
            
        Returns:
            Список задач
        """
        params = {"chunk": str(chunk)}
        response = self._make_request("GET", "/tasks/", params=params)
        tasks = response.json()
        
        logger.debug(f"Получено {len(tasks)} задач")
        return tasks
        
    def get_all_tasks(self) -> List[Dict[str, Any]]:
        """
        Получает все задачи, используя пагинацию.
        
        Returns:
            Список всех задач
        """
        all_tasks = []
        chunk = 1
        
        while chunk <= 100:  # Ограничение для безопасности
            try:
                tasks = self.get_tasks(chunk=chunk)
                if not tasks:
                    break
                    
                all_tasks.extend(tasks)
                chunk += 1
                    
            except FQMAPIError:
                break
                
        logger.info(f"Получено всего {len(all_tasks)} задач")
        return all_tasks


def create_api_client(config: Dict[str, Any]) -> FQMAPIClient:
    """
    Создает экземпляр API клиента на основе конфигурации.
    
    Args:
        config: Конфигурация API из config файла
        
    Returns:
        Настроенный экземпляр FQMAPIClient
    """
    return FQMAPIClient(
        base_url=config["base_url"],
        api_key=config["api_key"],
        timeout=config.get("timeout", 30),
        retry_attempts=config.get("retry_attempts", 3),
        retry_delay=config.get("retry_delay", 5)
    )