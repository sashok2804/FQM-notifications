#!/usr/bin/env python3
"""
Основной файл системы мониторинга очереди университета.
Обеспечивает CLI интерфейс и daemon функциональность.
"""

import os
import sys
import signal
import time
import subprocess
from pathlib import Path
from typing import Optional

import click
import daemon
from lockfile import FileLock

# Добавляем текущую директорию в путь для импорта модулей
sys.path.insert(0, str(Path(__file__).parent))

from core.config_manager import ConfigManager
from core.monitor import create_queue_monitor, QueueMonitor
from utils.logger import setup_logger


# Глобальные переменные для daemon режима
monitor_instance: Optional[QueueMonitor] = None
config_manager_instance: Optional[ConfigManager] = None


def signal_handler(signum, frame):
    """Обработчик сигналов для graceful shutdown."""
    global monitor_instance
    
    print(f"\nПолучен сигнал {signum}, завершаем работу...")
    
    if monitor_instance:
        monitor_instance.stop_monitoring()
        
    sys.exit(0)


def setup_signal_handlers():
    """Настраивает обработчики сигналов."""
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)


@click.group()
@click.option('--config-dir', '-c', default='config', 
              help='Путь к директории с конфигурационными файлами')
@click.pass_context
def cli(ctx, config_dir):
    """Система мониторинга очереди университета."""
    ctx.ensure_object(dict)
    ctx.obj['config_dir'] = config_dir


@cli.command()
@click.pass_context
def start(ctx):
    """Запускает мониторинг в daemon режиме."""
    config_dir = ctx.obj['config_dir']
    
    try:
        # Загружаем конфигурацию
        config_manager = ConfigManager(config_dir)
        admin_config = config_manager.load_admin_config()
        
        # Настраиваем логирование
        logger_instance = setup_logger(config_manager.get_logging_config())
        logger = logger_instance.get_logger('main')
        
        # Получаем настройки daemon
        daemon_config = admin_config.get('daemon', {})
        pid_file = daemon_config.get('pid_file', '/tmp/queue_monitor.pid')
        working_dir = daemon_config.get('working_directory', '.')
        
        # Проверяем, не запущен ли уже daemon
        if os.path.exists(pid_file):
            try:
                with open(pid_file, 'r') as f:
                    old_pid = int(f.read().strip())
                    
                # Проверяем, существует ли процесс
                try:
                    os.kill(old_pid, 0)
                    click.echo(f"Мониторинг уже запущен (PID: {old_pid})")
                    return
                except OSError:
                    # Процесс не существует, удаляем старый PID файл
                    os.unlink(pid_file)
                    
            except (ValueError, IOError):
                # Некорректный PID файл, удаляем
                os.unlink(pid_file)
        
        click.echo("Запускаем мониторинг в daemon режиме...")
        
        # Создаем контекст daemon
        with daemon.DaemonContext(
            pidfile=FileLock(pid_file),
            working_directory=working_dir,
            umask=0o002,
            detach_process=True
        ):
            run_monitoring_daemon(config_manager)
            
    except Exception as e:
        click.echo(f"Ошибка запуска: {e}", err=True)
        sys.exit(1)


@cli.command()
def stop():
    """Останавливает daemon мониторинга."""
    pid_file = '/tmp/queue_monitor.pid'
    
    if not os.path.exists(pid_file):
        click.echo("Мониторинг не запущен")
        return
        
    try:
        with open(pid_file, 'r') as f:
            pid = int(f.read().strip())
            
        # Отправляем SIGTERM процессу
        os.kill(pid, signal.SIGTERM)
        
        # Ждем завершения
        for i in range(10):
            try:
                os.kill(pid, 0)  # Проверяем, существует ли процесс
                time.sleep(1)
            except OSError:
                break
        else:
            # Если процесс не завершился, принудительно убиваем
            try:
                os.kill(pid, signal.SIGKILL)
                click.echo("Процесс принудительно завершен")
            except OSError:
                pass
                
        # Удаляем PID файл
        try:
            os.unlink(pid_file)
        except OSError:
            pass
            
        click.echo("Мониторинг остановлен")
        
    except (ValueError, IOError, OSError) as e:
        click.echo(f"Ошибка остановки: {e}")
        try:
            os.unlink(pid_file)
        except OSError:
            pass


@cli.command()
@click.pass_context
def status(ctx):
    """Показывает статус мониторинга."""
    config_dir = ctx.obj['config_dir']
    pid_file = '/tmp/queue_monitor.pid'
    
    # Проверяем запущен ли daemon
    daemon_running = False
    daemon_pid = None
    
    if os.path.exists(pid_file):
        try:
            with open(pid_file, 'r') as f:
                daemon_pid = int(f.read().strip())
                
            os.kill(daemon_pid, 0)  # Проверяем существование процесса
            daemon_running = True
            
        except (ValueError, IOError, OSError):
            # Удаляем некорректный PID файл
            try:
                os.unlink(pid_file)
            except OSError:
                pass
    
    click.echo("=== Статус системы мониторинга очереди ===")
    click.echo(f"Daemon: {'🟢 Запущен' if daemon_running else '🔴 Остановлен'}")
    
    if daemon_running:
        click.echo(f"PID: {daemon_pid}")
        
    # Проверяем конфигурацию
    try:
        config_manager = ConfigManager(config_dir)
        errors = config_manager.validate_config_files()
        
        if not errors:
            click.echo("Конфигурация: 🟢 Валидна")
            
            # Показываем основную информацию
            admin_config = config_manager.load_admin_config()
            user_config = config_manager.load_user_config()
            
            click.echo(f"API URL: {admin_config['api']['base_url']}")
            click.echo(f"Интервал проверки: {admin_config['monitoring']['check_interval']} сек")
            
            enabled_rules = [r for r in user_config.get('notification_rules', []) if r.get('enabled')]
            click.echo(f"Активных правил уведомлений: {len(enabled_rules)}")
            
            user_editable = config_manager.is_user_config_editable()
            click.echo(f"Редактирование пользовательского конфига: {'🟢 Разрешено' if user_editable else '🔴 Запрещено'}")
            
        else:
            click.echo("Конфигурация: 🔴 Ошибки")
            for error in errors:
                click.echo(f"  - {error}")
                
        # Проверяем API
        if not errors:
            from core.api_client import create_api_client
            api_client = create_api_client(config_manager.get_api_config())
            
            if api_client.health_check():
                click.echo("API: 🟢 Доступен")
            else:
                click.echo("API: 🔴 Недоступен")
                
    except Exception as e:
        click.echo(f"Ошибка проверки: {e}")


@cli.command()
@click.pass_context
def foreground(ctx):
    """Запускает мониторинг в foreground режиме (для отладки)."""
    config_dir = ctx.obj['config_dir']
    
    try:
        click.echo("🔄 Загружаем конфигурацию...")
        
        # Загружаем конфигурацию
        config_manager = ConfigManager(config_dir)
        
        # Проверяем наличие конфигов
        admin_config_path = Path(config_dir) / "admin_config.yaml"
        user_config_path = Path(config_dir) / "../build/user_config.yaml"
        
        if not admin_config_path.exists():
            click.echo(f"❌ Административный конфиг не найден: {admin_config_path}")
            click.echo("💡 Создайте конфигурационные файлы")
            return
            
        if not user_config_path.exists():
            click.echo(f"❌ Пользовательский конфиг не найден: {user_config_path}")
            click.echo("💡 Создайте конфигурационные файлы")
            return
            
        click.echo("✅ Конфигурационные файлы найдены")
        
        # Валидируем конфигурацию
        errors = config_manager.validate_config_files()
        if errors:
            click.echo("❌ Ошибки в конфигурации:")
            for error in errors:
                click.echo(f"  - {error}")
            return
            
        click.echo("✅ Конфигурация валидна")
        
        # Настраиваем логирование
        click.echo("🔄 Настраиваем логирование...")
        logger_instance = setup_logger(config_manager.get_logging_config())
        logger = logger_instance.get_logger('main')
        
        logger.info("Запускаем мониторинг в foreground режиме")
        click.echo("✅ Логирование настроено")
        
        # Настраиваем обработчики сигналов
        setup_signal_handlers()
        
        # Создаем и запускаем монитор
        click.echo("🔄 Создаем монитор очереди...")
        global monitor_instance, config_manager_instance
        config_manager_instance = config_manager
        
        try:
            monitor_instance = create_queue_monitor(config_manager)
            click.echo("✅ Монитор создан")
        except Exception as e:
            click.echo(f"❌ Ошибка создания монитора: {e}")
            logger.error(f"Ошибка создания монитора: {e}")
            return
        
        click.echo("🔄 Запускаем мониторинг...")
        try:
            monitor_instance.start_monitoring()
            click.echo("✅ Мониторинг запущен в foreground режиме")
            click.echo("⏹️  Нажмите Ctrl+C для остановки")
        except Exception as e:
            click.echo(f"❌ Ошибка запуска мониторинга: {e}")
            logger.error(f"Ошибка запуска мониторинга: {e}")
            return
        
        # Ждем завершения
        try:
            while monitor_instance._is_running:
                time.sleep(1)
        except KeyboardInterrupt:
            click.echo("\n🔄 Получен сигнал завершения...")
            
    except Exception as e:
        click.echo(f"❌ Критическая ошибка: {e}", err=True)
        import traceback
        click.echo(f"Traceback: {traceback.format_exc()}", err=True)
        sys.exit(1)
    finally:
        if 'monitor_instance' in globals() and monitor_instance:
            click.echo("🔄 Останавливаем мониторинг...")
            monitor_instance.stop_monitoring()
            click.echo("✅ Мониторинг остановлен")


@cli.command()
@click.pass_context
def check(ctx):
    """Выполняет однократную проверку очереди без запуска мониторинга."""
    config_dir = ctx.obj['config_dir']
    
    try:
        config_manager = ConfigManager(config_dir)
        logger_instance = setup_logger(config_manager.get_logging_config())
        
        monitor = create_queue_monitor(config_manager)
        
        click.echo("Выполняем проверку очереди...")
        
        # Получаем информацию об очереди
        queue_info = monitor.get_current_queue_info()
        
        if 'error' in queue_info:
            click.echo(f"Ошибка: {queue_info['error']}")
            return
            
        click.echo("\n=== Текущее состояние очереди ===")
        click.echo(f"Всего тикетов: {queue_info['total_tickets']}")
        click.echo(f"Всего задач: {queue_info['total_tasks']}")
        
        if queue_info['office_queues']:
            click.echo("\nОчереди по офисам:")
            for office_id, info in queue_info['office_queues'].items():
                click.echo(f"  Офис {office_id}: {info['count']} тикетов")
                if info['tickets']:
                    click.echo(f"    Тикеты: {', '.join(info['tickets'])}")
                    
        if queue_info['task_queues']:
            click.echo("\nОчереди по задачам:")
            for task_id, info in queue_info['task_queues'].items():
                click.echo(f"  {info['task_name']}: {info['count']} тикетов")
                if info['tickets']:
                    click.echo(f"    Тикеты: {', '.join(info['tickets'])}")
                    
    except Exception as e:
        click.echo(f"Ошибка: {e}", err=True)


def run_monitoring_daemon(config_manager: ConfigManager):
    """Запускает мониторинг в daemon режиме."""
    global monitor_instance, config_manager_instance
    
    # Настраиваем обработчики сигналов
    setup_signal_handlers()
    
    try:
        # Создаем монитор
        config_manager_instance = config_manager
        monitor_instance = create_queue_monitor(config_manager)
        
        # Запускаем мониторинг
        monitor_instance.start_monitoring()
        
        # Основной цикл daemon - просто ждем
        while monitor_instance._is_running:
            time.sleep(1)
            
    except Exception as e:
        # В daemon режиме ошибки логируем, а не выводим в консоль
        import logging
        logger = logging.getLogger('main')
        logger.error(f"Критическая ошибка в daemon: {e}")
        
        if monitor_instance:
            monitor_instance.stop_monitoring()


if __name__ == '__main__':
    cli()