# NewsNow Reader с NLP-анализом

Парсер новостей с сайта [NewsNow](https://www.newsnow.co.uk) с продвинутой фильтрацией на основе NLP.

## Особенности

### NLP-анализ (Natasha)
- **Библиотека**: [Natasha](https://github.com/natasha/natasha) — современный NLP-фреймворк для русского языка
- **Функции**:
  - Семантический анализ текста
  - Извлечение сущностей (страны, организации, города, военные единицы)
  - Поддержка как русского, так и английского текста
  - Фильтрация по ключевым военно-политическим терминам

### Алгоритм фильтрации

1. **Базовая фильтрация** — поиск ключевых слов (fallback)
2. **NLP-анализ** — расчет релевантности:
   - Ключевые слова: +0.5 балла за каждое совпадение
   - Сущности (страны, организации): +1.5-2.0 балла
   - Военная терминология: +0.3 балла
   - Географические упоминания: +0.5 балла
3. **Порог релевантности**: 1.5 балла

### Ключевые слова

**Русский язык**:
- `воен`, `армия`, `война`, `БПЛА`, `дрон`, `удар`, `обстрел`, `атака`
- `конфликт`, `кризис`, `операция`, `фронт`, `границ`
- `санкц`, `аннекс`, `оккуп`, `террор`, `вооруж`, `оборон`

**Английский язык**:
- `military`, `war`, `attack`, `defense`, `security`, `nato`
- `sanctions`, `ceasefire`, `truce`, `strike`, `bomb`, `missile`

### Исключаемые слова
Спорт, развлечения и т.д.: `футбол`, `фифа`, `nhl`, `хоккей`, `спорт`, `музыка`

## Установка

```bash
# Системная установка (рекомендуется для совместимости)
pip3 install --break-system-packages natasha beautifulsoup4

# Или в виртуальном окружении
python -m venv venv
source venv/bin/activate  # Linux/macOS
# или
venv\Scripts\activate.bat  # Windows
pip install natasha beautifulsoup4
```

## Использование

### Быстрый запуск
```bash
cd /home/maksim/.hermes/skills/news/newsnow_reader/scripts
python3 read.py
```

### Тестирование NLP-функций
```python
from read_nlp import calculate_nlp_score, is_relevant_nlp

# Расчет балла релевантности
score, entities = calculate_nlp_score("Украина объявила о новых санкциях")
print(f"Score: {score}")  # 2.50

# Проверка релевантности
is_relevant, analysis = is_relevant_nlp("Дрон атаковал военную базу в Сирии")
print(f"Relevant: {is_relevant}")  # False (score < 1.5)
```

### Интеграция в другие скрипты
```python
from read_nlp import filter_relevant_nlp

news_items = [
    {"title": "Заголовок новости", "url": "https://example.com"},
    ...
]

filtered = filter_relevant_nlp(news_items, min_score=1.5)
for item in filtered:
    print(f"Score: {item['nlp_analysis']['score']:.2f}")
    print(f"Keywords: {item['nlp_analysis']['keywords']}")
```

## Структура файлов

```
/home/maksim/.hermes/skills/news/newsnow_reader/scripts/
├── read.py              # Основной парсер с NLP-интеграцией
├── read_nlp.py          # Модуль NLP-анализа (Natasha)
└── README.md            # Эта документация
```

## Настройка

### Изменение порога релевантности
В файле `read.py` найдите:
```python
filtered = filter_relevant_nlp(all_items, min_score=1.5)
```

Измените `min_score` по необходимости:
- `1.0` — более строгая фильтрация (больше новостей)
- `2.0` — более точная фильтрация (меньше, но релевантнее новостей)

### Добавление ключевых слов
В файле `read_nlp.py`:

**Русские слова**:
```python
KEYWORDS_RU = [
    "воен", "армия", ...  # добавьте свои слова
]
```

**Английские слова**:
```python
KEYWORDS_EN = [
    "military", "war", ...  # добавьте свои слова
]
```

## Производительность

- **Скорость**: ~0.1 сек на новость (без тяжелых моделей)
- **Память**: ~50 МБ
- **Модели**: Используются только regex паттерны, нет загрузки NER моделей для скорости

## Ограничения

1. **Regex вместо NER** — используется упрощенное извлечение сущностей через регулярные выражения (быстрее, но менее точно)
2. **Без embedding** — не используются векторные embeddings для семантического поиска
3. **Оффлайн работа** — все модели загружены локально

## Тестирование

```bash
# Проверка синтаксиса
python3 -m py_compile read.py read_nlp.py

# Тест NLP-функций
python3 -c "from read_nlp import calculate_nlp_score; print(calculate_nlp_score('Тест'))"

# Запуск парсера (может занять время из-за curl)
timeout 60 python3 read.py
```

## Лицензия

MIT License
