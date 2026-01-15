import os
import logging
import requests
import re
from flask import Flask
from bs4 import BeautifulSoup
from datetime import datetime
import threading
import time
from telegram import Bot
from telegram.error import TelegramError

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Конфигурация
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')

# Глобальные переменные
found_items = {}
monitoring_active = False

def send_telegram_message(message, parse_mode='HTML'):
    """Отправка сообщения в Telegram"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("⚠️ Telegram не настроен")
        return False
    
    try:
        bot = Bot(token=TELEGRAM_BOT_TOKEN)
        bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message, parse_mode=parse_mode)
        logger.info(f"📨 Отправлено в Telegram: {message[:50]}...")
        return True
    except TelegramError as e:
        logger.error(f"❌ Ошибка Telegram: {e}")
        return False

def parse_funpay_black_russia():
    """РАБОЧИЙ парсер для FunPay (Black Russia)"""
    try:
        url = "https://funpay.com/chips/186/"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        }
        
        logger.info("🎯 Парсинг Black Russia на FunPay...")
        response = requests.get(url, headers=headers, timeout=15)
        
        if response.status_code != 200:
            logger.error(f"❌ HTTP ошибка: {response.status_code}")
            return []
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Ищем ВСЕ карточки товаров
        cards = soup.find_all('a', class_='tc-item')
        logger.info(f"📦 Найдено карточек: {len(cards)}")
        
        items = []
        
        # Обрабатываем первые 50 карточек (для скорости)
        for card in cards[:50]:
            try:
                # 1. Извлекаем сервер
                server_elem = card.find('div', class_='tc-server')
                if not server_elem:
                    # Если нет сервера, пропускаем
                    continue
                
                server = server_elem.get_text(strip=True)
                
                # 2. Извлекаем продавца
                seller_elem = card.find('div', class_='media-user-name')
                seller = seller_elem.get_text(strip=True) if seller_elem else "Неизвестен"
                
                # 3. Извлекаем цену (ПРАВИЛЬНО!)
                price_elem = card.find('div', class_='tc-price')
                if not price_elem:
                    continue
                
                price_text = price_elem.get_text(strip=True)
                
                # Правильное извлечение цены (учитываем десятичные)
                # Пример: "41.55₽" → 41.55
                price_match = re.search(r'([\d,.]+)', price_text.replace(' ', '').replace(' ', ''))
                if not price_match:
                    continue
                
                # Преобразуем в float
                price_str = price_match.group(1).replace(',', '.')
                try:
                    price = float(price_str)
                except:
                    continue
                
                # Фильтр по цене (в рублях)
                if price < 10 or price > 50000:
                    continue
                
                # 4. Извлекаем ссылку
                href = card.get('href', '')
                if href.startswith('/'):
                    link = f"https://funpay.com{href}"
                else:
                    link = href
                
                # 5. Проверяем онлайн статус
                seller_online = card.get('data-online') == '1'
                
                # ТОЛЬКО онлайн продавцы (по вашему требованию)
                if not seller_online:
                    continue
                
                # 6. Формируем ID товара
                item_id = f"{server}_{seller}_{price}_{link}"
                
                # 7. Формируем название
                title = f"Black Russia - Вирты | {server} | {seller}"
                
                items.append({
                    'id': item_id,
                    'title': title,
                    'price': price,
                    'link': link,
                    'server': server,
                    'seller': seller,
                    'seller_online': seller_online,
                    'raw_price_text': price_text
                })
                
                logger.info(f"   ✅ [ОНЛАЙН] {server} - {seller} - {price} руб.")
                
            except Exception as e:
                logger.debug(f"⚠️ Ошибка карточки: {e}")
                continue
        
        logger.info(f"🎯 Найдено товаров (онлайн): {len(items)}")
        return items
        
    except Exception as e:
        logger.error(f"💥 Ошибка парсинга: {e}")
        return []

def check_new_items():
    """Проверка новых товаров"""
    global found_items
    
    if not monitoring_active:
        return
    
    logger.info("🔍 Проверка новых товаров...")
    
    items = parse_funpay_black_russia()
    
    for item in items:
        item_id = item['id']
        if item_id not in found_items:
            found_items[item_id] = item
            
            # Отправляем уведомление в Telegram
            message = (
                f"🎮 <b>НОВОЕ ПРЕДЛОЖЕНИЕ BLACK RUSSIA</b>\n\n"
                f"📦 <b>Сервер:</b> {item['server']}\n"
                f"👤 <b>Продавец:</b> {item['seller']}\n"
                f"💰 <b>Цена:</b> {item['price']} руб.\n"
                f"🟢 <b>Статус:</b> Продавец онлайн\n"
                f"🔗 <a href='{item['link']}'>Купить на FunPay</a>\n\n"
                f"⏰ {datetime.now().strftime('%H:%M:%S')}"
            )
            send_telegram_message(message)
    
    logger.info(f"📊 Всего в памяти: {len(found_items)} товаров")

def monitoring_loop():
    """Цикл мониторинга"""
    global monitoring_active
    
    logger.info("🔄 Мониторинг запущен")
    
    while monitoring_active:
        try:
            check_new_items()
            # Ждем 30 секунд
            for _ in range(30):
                if not monitoring_active:
                    break
                time.sleep(1)
        except Exception as e:
            logger.error(f"❌ Ошибка мониторинга: {e}")
            time.sleep(10)

# ==================== FLASK ROUTES ====================

@app.route('/')
def index():
    return f'''
    <!DOCTYPE html>
    <html>
    <head>
        <title>FunPay Hunter - РАБОЧАЯ версия</title>
        <meta charset="utf-8">
        <style>
            body {{ font-family: Arial; margin: 40px; }}
            .card {{ background: #f8f9fa; padding: 20px; border-radius: 10px; margin: 20px 0; }}
            .btn {{ display: inline-block; padding: 10px 20px; margin: 5px; color: white; text-decoration: none; border-radius: 5px; }}
            .btn-green {{ background: #28a745; }}
            .btn-blue {{ background: #007bff; }}
            .btn-red {{ background: #dc3545; }}
            .btn-orange {{ background: #fd7e14; }}
        </style>
    </head>
    <body>
        <h1>🚀 FunPay Hunter - РАБОЧАЯ версия</h1>
        
        <div class="card">
            <h3>📊 Статус системы</h3>
            <p><strong>Мониторинг:</strong> {'🟢 АКТИВЕН' if monitoring_active else '🔴 ОСТАНОВЛЕН'}</p>
            <p><strong>Найдено товаров:</strong> {len(found_items)}</p>
            <p><strong>Время:</strong> {datetime.now().strftime("%H:%M:%S")}</p>
            <p><strong>Telegram:</strong> {'✅ Настроен' if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID else '❌ Не настроен'}</p>
        </div>
        
        <div>
            <a href="/test" class="btn btn-blue">🔍 Тест парсинга</a>
            <a href="/start_monitor" class="btn btn-green">▶️ Запустить мониторинг</a>
            <a href="/stop_monitor" class="btn btn-red">⏹️ Остановить мониторинг</a>
            <a href="/check" class="btn btn-blue">🔄 Проверить сейчас</a>
        </div>
        
        <div class="card">
            <h3>🎯 Что делает этот парсер:</h3>
            <ul>
                <li>✅ Парсит страницу Black Russia на FunPay</li>
                <li>✅ Находит только онлайн продавцов</li>
                <li>✅ Правильно извлекает цены (41.55₽ → 41.55 руб)</li>
                <li>✅ Отправляет уведомления в Telegram</li>
                <li>✅ Фильтрует по цене (10-50000 руб)</li>
            </ul>
        </div>
    </body>
    </html>
    '''

@app.route('/test')
def test():
    """Тест парсинга"""
    items = parse_funpay_black_russia()
    
    if items:
        result = f"<h2>✅ Найдено {len(items)} товаров (онлайн продавцы):</h2>"
        for item in items:
            result += f'''
            <div style="border:1px solid #ddd; padding:15px; margin:10px; border-radius:5px;">
                <h4>{item['title']}</h4>
                <p><strong>Цена:</strong> {item['price']} руб. (исходный текст: "{item['raw_price_text']}")</p>
                <p><strong>Сервер:</strong> {item['server']}</p>
                <p><strong>Продавец:</strong> {item['seller']}</p>
                <p><strong>Статус:</strong> {'🟢 Онлайн' if item['seller_online'] else '🔴 Офлайн'}</p>
                <p><a href="{item['link']}" target="_blank">Открыть на FunPay</a></p>
            </div>
            '''
    else:
        result = '''
        <div style="background:#f8d7da; padding:20px; border-radius:5px;">
            <h2>❌ Товары не найдены</h2>
            <p>Возможные причины:</p>
            <ul>
                <li>Нет онлайн продавцов в данный момент</li>
                <li>Проблемы с подключением к FunPay</li>
                <li>Изменена структура сайта</li>
            </ul>
            <p>Попробуйте позже или проверьте логи.</p>
        </div>
        '''
    
    return f'''
    <!DOCTYPE html>
    <html>
    <head><title>Тест парсинга</title></head>
    <body style="font-family:Arial; margin:20px;">
        <a href="/">← Назад</a>
        {result}
    </body>
    </html>
    '''

@app.route('/start_monitor')
def start_monitor():
    """Запуск мониторинга"""
    global monitoring_active
    
    if not monitoring_active:
        monitoring_active = True
        thread = threading.Thread(target=monitoring_loop)
        thread.daemon = True
        thread.start()
        
        send_telegram_message("✅ <b>Мониторинг запущен!</b>\nБот начал отслеживать новые предложения Black Russia.")
        
        return '''
        <!DOCTYPE html>
        <html>
        <body style="font-family:Arial; margin:20px;">
            <a href="/">← Назад</a>
            <h2>✅ Мониторинг запущен</h2>
            <p>Бот начал отслеживать новые предложения.</p>
            <p>Проверка каждые 30 секунд.</p>
            <p>Вы получите уведомление в Telegram при появлении новых товаров.</p>
        </body>
        </html>
        '''
    else:
        return '''
        <!DOCTYPE html>
        <html>
        <body style="font-family:Arial; margin:20px;">
            <a href="/">← Назад</a>
            <h2>⚠️ Мониторинг уже запущен</h2>
        </body>
        </html>
        '''

@app.route('/stop_monitor')
def stop_monitor():
    """Остановка мониторинга"""
    global monitoring_active
    monitoring_active = False
    
    send_telegram_message("⏸️ <b>Мониторинг остановлен</b>")
    
    return '''
    <!DOCTYPE html>
    <html>
    <body style="font-family:Arial; margin:20px;">
        <a href="/">← Назад</a>
        <h2>⏸️ Мониторинг остановлен</h2>
        <p>Бот больше не проверяет новые предложения.</p>
    </body>
    </html>
    '''

@app.route('/check')
def manual_check():
    """Ручная проверка"""
    check_new_items()
    return f'''
    <!DOCTYPE html>
    <html>
    <body style="font-family:Arial; margin:20px;">
        <a href="/">← Назад</a>
        <h2>🔍 Проверка выполнена</h2>
        <p>Проверено на наличие новых предложений.</p>
        <p>Найдено товаров: {len(found_items)}</p>
    </body>
    </html>
    '''

@app.route('/health')
def health():
    return "OK"

# Запуск приложения
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port, debug=False)
