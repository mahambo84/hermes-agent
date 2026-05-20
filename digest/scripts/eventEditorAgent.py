# eventEditorAgent - process author payload with style rules

import json

def process_author_payload(author_input, event_context):
    """
    Редактирует payload автора по style rules:
    - official_statement: прямая цитата/перефразирование официального документа без интерпретации
    - media_analytic: медиа-отчет с атрибуцией, может содержать контекст/анализ
    
    Критерии для style_profile:
    - Если текст — прямой пересказ заявления/документа с атрибуцией → official_statement
    - Если текст — медиа-отчет о событии/заявлении → media_analytic
    """
    
    title = author_input.get('title', '')
    thesis = author_input.get('thesis', '')
    source_url = author_input.get('source_url', '')
    published_at = author_input.get('published_at', '')
    citations = author_input.get('citations', [])
    
    # Определяем style_profile
    # Текст содержит атрибуцию ("говорится в заявлении", "В документе утверждается")
    # Это медиа-отчет о заявлении Белого дома, а не само заявление
    style_profile = "media_analytic" if any(phrase in title.lower() for phrase in [
        'говорится', 'утверждается', 'сообщается', 'по словам', 
        'сказал', 'сказали', 'отметил', 'указал'
    ]) else "official_statement"
    
    # Очищаем текст (cleaned_text) — объединяем title и thesis в один coherent текст
    # Убираем дублирование информации, сохраняем ключевые факты
    
    cleaned_parts = []
    
    # Берем основную информацию из title
    if title:
        # Убираем избыточную атрибуцию для cleaner текста
        clean_title = title.replace('говорится в заявлении', '').replace('В документе утверждается', '')
        clean_title = clean_title.strip()
        cleaned_parts.append(clean_title)
    
    # Добавляем тезис (если есть новая информация)
    if thesis:
        # Избегаем дублирования с title
        combined_text = ' '.join(cleaned_parts)
        if thesis not in combined_text:
            cleaned_parts.append(thesis)
    
    cleaned_text = ' '.join(cleaned_parts).strip()
    
    # Формируем результат
    result = {
        "payload": {
            "cleaned_text": cleaned_text,
            "style_profile": style_profile
        }
    }
    
    return json.dumps(result, ensure_ascii=False)

# Пример использования:
if __name__ == "__main__":
    author_input = {
        "title": "Трамп и Си Цзиньпин подтвердили общую цель \"денуклеаризации\" КНДР, говорится в заявлении, размещенном на сайте Белого дома. В документе утверждается, что лидеры США и Китая согласились в том, что у Ирана не должно быть ядерного оружия, а также призвали к открытию Ормузского пролива.",
        "thesis": "Лидеры США (Трамп) и Китая (Си Цзиньпин) подтвердили общую цель денуклеаризации КНДР, согласились, что у Ирана не должно быть ядерного оружия, и призвали к открытию Ормузского пролива",
        "source_url": "https://t.me/tass_agency/376279",
        "published_at": "2026-05-17T22:08:56",
        "citations": [{"source_url": "https://t.me/tass_agency/376279"}]
    }
    
    event_context = {
        "event_id": "ev_cluster_56",
        "title": "Трамп и Си Цзиньпин подтвердили общую цель \"денуклеаризации\" КНДР, говорится в заявлении, размещенном на сайте Белого дома. В документе утверждается, что лидеры США и Китая согласились в том, что у Ирана не должно быть ядерного оружия, а также призвали к открытию Ормузского пролива.",
        "source_url": "https://t.me/tass_agency/376279",
        "published_at": "2026-05-17T22:08:56"
    }
    
    print(process_author_payload(author_input, event_context))
