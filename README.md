# Система мониторинга очереди университета

Автоматическая система для отслеживания новых тикетов в электронной очереди университета с настраиваемыми уведомлениями для сотрудников.

## Возможности

- 🔄 **Автоматический мониторинг** - непрерывное отслеживание новых тикетов через FQM API
- 📢 **Настраиваемые уведомления** - desktop и звуковые уведомления с гибкими шаблонами
- 🎯 **Фильтрация по офисам и услугам** - уведомления только для нужных office_id/task_id
- 🛡️ **Защита от спама** - интеллектуальная система предотвращения дублирования уведомлений
- 📊 **Подробное логирование** - автоматическая ротация и очистка логов
- 🚀 **Daemon режим** - работа в фоне с автозапуском системы
- ⚙️ **Горячая перезагрузка** - изменение настроек уведомлений без перезапуска

## Системные требования

- **ОС**: Linux (протестировано на RedOS)
- **Python**: 3.8+
- **Desktop Environment**: для desktop уведомлений
- **Audio**: ALSA/PulseAudio для звуковых уведомлений
- **Сеть**: доступ к FQM API серверу

## Установка

### 1. Клонирование и установка зависимостей

```bash
# Клонируем репозиторий
git clone <repository_url>
cd queue_monitor

# Создаем виртуальное окружение
python3 -m venv venv
source venv/bin/activate

# Устанавливаем зависимости
pip install -r requirements.txt
```

### 2. Создание конфигурационных файлов

```bash
# Создаем примеры конфигурации
python main.py config --create-example

# Редактируем основной конфиг
nano config/main_config.yaml

# Настраиваем уведомления
nano config/notifications_config.yaml
```

### 3. Настройка конфигурации

#### Основная конфигурация (`config/main_config.yaml`)

```yaml
api:
  base_url: "https://your-queue-server.university.ru"
  api_key: "your_real_api_key_here"
  timeout: 30

monitoring:
  check_interval: 60  # проверка каждые 60 секунд
  initial_notification: true

notifications:
  desktop:
    enabled: true
    duration: 5000
  sound:
    enabled: true
    system_sound: true  # или путь к файлу
    volume: 0.8

logging:
  level: "INFO"
  max_days: 7
```

#### Настройка уведомлений (`config/notifications_config.yaml`)

```yaml
notifications:
  - name: "Деканат - Справки"
    office_id: 1
    task_id: 5
    enabled: true
    title_template: "🎓 Новый студент в очереди"
    message_template: |
      Офис: Деканат
      Услуга: Справки
      Тикет: {ticket_number}
      В очереди: {queue_count} чел.
    priority: "high"
    
  # Можно добавить больше правил...
```

### 4. Проверка конфигурации

```bash
# Проверяем валидность конфигов
python main.py config

# Проверяем подключение к API и текущее состояние
python main.py status
```

## Использование

### Основные команды

```bash
# Запуск в daemon режиме (фоновый процесс)
python main.py start

# Остановка daemon
python main.py stop

# Проверка статуса
python main.py status

# Запуск в foreground для отладки
python main.py foreground

# Однократная проверка очереди
python main.py check

# Валидация конфигурации
python main.py config
```

### Автозапуск с системой

Создайте systemd service файл:

```bash
sudo nano /etc/systemd/system/queue-monitor.service
```

```ini
[Unit]
Description=University Queue Monitor
After=network.target

[Service]
Type=forking
User=queue-monitor
Group=queue-monitor
WorkingDirectory=/opt/queue_monitor
ExecStart=/opt/queue_monitor/venv/bin/python /opt/queue_monitor/main.py start
ExecStop=/opt/queue_monitor/venv/bin/python /opt/queue_monitor/main.py stop
PIDFile=/tmp/queue_monitor.pid
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Активируйте сервис:

```bash
sudo systemctl daemon-reload
sudo systemctl enable queue-monitor.service
sudo systemctl start queue-monitor.service
```

## Настройка уведомлений

### Доступные переменные в шаблонах

- `{ticket_number}` - номер тикета
- `{ticket_id}` - ID тикета  
- `{office_id}` - ID офиса
- `{task_id}` - ID задачи/услуги
- `{timestamp}` - полная дата и время
- `{date}` - только дата
- `{time}` - только время
- `{queue_count}` - количество людей в очереди
- `{total_tickets}` - общее количество тикетов

### Приоритеты уведомлений

- `urgent` - критические уведомления (10 сек, 2 звука)
- `high` - важные (7 сек, 1 звук)  
- `normal` - обычные (5 сек, 1 звук)
- `low` - информационные (3 сек, без звука)

### Фильтрация уведомлений

```yaml
# Для конкретного офиса и услуги
office_id: 1
task_id: 5

# Для нескольких услуг одного офиса  
office_id: 2
task_id: [3, 7, 12]

# Для всех офисов (глобальное уведомление)
office_id: null
task_id: null
```

## Мониторинг и логи

### Логи

Логи сохраняются в директории `logs/` с автоматической ротацией:

```bash
# Просмотр текущих логов
tail -f logs/queue_monitor_$(date +%Y-%m-%d).log

# Поиск ошибок
grep ERROR logs/queue_monitor_*.log
```

### Статистика работы

```bash
# Общий статус системы
python main.py status

# Детальная проверка очереди
python main.py check
```

## Устранение неполадок

### Часто встречающиеся проблемы

#### 1. Desktop уведомления не работают

```bash
# Проверьте DISPLAY переменную
echo $DISPLAY

# Для SSH подключений
export DISPLAY=:0

# Проверьте службу уведомлений
systemctl --user status notification-daemon
```

#### 2. Звук не воспроизводится

```bash
# Проверьте PulseAudio
pulseaudio --check -v

# Проверьте ALSA
aplay -l

# Тест звука
paplay /usr/share/sounds/alsa/Front_Left.wav
```

#### 3. API недоступен

```bash
# Проверьте подключение
curl -H "Authorization: your_api_key" https://your-server/api/v1/tasks/

# Проверьте настройки в конфиге
python main.py config
```

#### 4. Права доступа

```bash
# Убедитесь что пользователь может создавать PID файл
touch /tmp/queue_monitor.pid

# Проверьте права на логи
ls -la logs/
```

### Отладка

Для детальной отладки запустите в foreground режиме:

```bash
# С отладочными логами
python main.py foreground

# Изменить уровень логирования в config/main_config.yaml
logging:
  level: "DEBUG"
```

## Безопасность

### Рекомендации

1. **API ключи**: Храните в защищенном конфиге с ограниченными правами
2. **Пользователь**: Создайте отдельного пользователя для сервиса
3. **Логи**: Настройте ротацию и не логируйте чувствительные данные
4. **Сеть**: Используйте HTTPS для API подключений

### Создание пользователя для сервиса

```bash
# Создаем системного пользователя
sudo useradd -r -s /bin/false -d /opt/queue_monitor queue-monitor

# Настраиваем права
sudo chown -R queue-monitor:queue-monitor /opt/queue_monitor
sudo chmod 600 /opt/queue_monitor/config/*.yaml
```

## API Reference

### Структура тикета

```json
{
  "id": 123,
  "number": "A001",
  "timestamp": "2025-08-11T10:30:00Z",
  "office_id": 1,
  "task_id": 5,
  "p": false,  // processed
  "pdt": null  // pulled datetime
}
```

### Поддерживаемые эндпоинты FQM API

- `GET /api/v1/tickets/` - список тикетов
- `GET /api/v1/tickets/{id}` - конкретный тикет
- `GET /api/v1/tasks/` - список задач/услуг
- `GET /api/v1/tickets/pull` - извлечение тикета

## Разработка

### Структура проекта

```
queue_monitor/
├── main.py              # CLI и точка входа
├── core/               # Основные модули
│   ├── config_manager.py
│   ├── api_client.py
│   ├── notifications.py
│   └── monitor.py
├── utils/              # Утилиты
│   ├── logger.py
│   └── validators.py
├── config/             # Конфигурация
│   ├── main_config.yaml
│   └── notifications_config.yaml
├── logs/               # Логи (авто-создание)
└── sounds/             # Звуковые файлы
```

### Тестирование

```bash
# Запуск тестов (если реализованы)
pytest tests/

# Линтинг кода  
flake8 queue_monitor/
black queue_monitor/
```

## Поддержка

### Логирование проблем

При возникновении проблем приложите:

1. Логи из `logs/` директории
2. Конфигурационные файлы (без API ключей)
3. Вывод `python main.py status`
4. Системную информацию (ОС, Python версия)

### Полезные команды для диагностики

```bash
# Системная информация
uname -a
python3 --version
cat /etc/os-release

# Проверка зависимостей
pip list | grep -E "(requests|plyer|pygame|pyyaml)"

# Проверка сети
ping your-queue-server.university.ru
curl -I https://your-queue-server.university.ru

# Проверка звука и дисплея
echo $DISPLAY
pulseaudio --check
```

---

*Система разработана для автоматизации работы с электронной очередью университета и повышения эффективности обслуживания студентов.*