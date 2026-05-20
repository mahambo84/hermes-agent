#!/usr/bin/env python3
"""
Проверка доступности NewsNow и TASS через Playwright для отладки.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.sync_api import sync_playwright

def check_page(url: str, name: str):
    print(f"\n{'='*60}")
    print(f"Проверка: {name} — {url}")
    print('='*60)
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            viewport={"width": 1920, "height": 1080}
        )
        page = context.new_page()
        
        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            html = page.content()
            
            # Проверяем статус
            status_code_elem = page.evaluate("() => document.documentElement.getAttribute('data-status-code')")
            print(f"Статус страницы: {status_code_elem or 'OK'}")
            
            # Ищем заголовки h1-h6
            headings = page.locator("h1,h2,h3,h4,h5,h6").map_inner_element(lambda el: el.text_content()) if hasattr(page.locator, "map_inner_element") else []
            
            # Простой способ — через evaluate
            headings_raw = page.evaluate("""() => Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6')).map(el => el.textContent.trim()).filter(t => t)""")
            print(f"H-заголовки ({len(headings_raw)}): {headings_raw[:5]}...")
            
            # Ищем ссылки с текстом
            links_raw = page.evaluate("""() => Array.from(document.querySelectorAll('a')).map(a => { const text = a.textContent.trim(); return text ? text : null; }).filter(t => t)""")
            print(f"Ссылок с текстом ({len(links_raw)}): {links_raw[:3]}...")
            
            # Сохраняем HTML для анализа
            output_file = Path("/home/maksim/.hermes/digest/runtime/debug_page.html")
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(html)
            print(f"HTML сохранён в {output_file}")
            
        except Exception as e:
            print(f"Ошибка: {e}")
        
        browser.close()

if __name__ == "__main__":
    check_page("https://www.newsnow.co.uk/h/", "NewsNow headlines")
    check_page("https://tass.ru/mezhdunarodnaya-panorama", "TASS международная панорама")
