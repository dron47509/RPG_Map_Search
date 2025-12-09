# RPG Map Search

Веб-приложение для быстрого поиска карт (изображения, GIF, видео) по текстовому запросу. Бэкенд на FastAPI использует CLIP для эмбеддингов, FAISS для поиска ближайших соседей и BLIP для автогенерации подписей к картам. Фронтенд — простое SPA на vanilla JS.

## Как устроено приложение
- `app/main.py` — точка входа FastAPI, инициализирует БД/индекс и отдает SPA.
- `app/api/search.py` — REST API: поиск, пересканирование, загрузка файлов/превью, управление тегами.
- `app/services/ingest.py` — индексация файлов, генерация эмбеддингов, сбор статей для БД.
- `app/services/scanner.py` — сканирование файловой системы и сравнение с БД.
- `app/embeddings/clip_model.py` — обертка вокруг open_clip для текстовых/визуальных эмбеддингов.
- `app/services/captioner.py` — BLIP-генератор подписей (использует Torch/transformers).
- `static/` — фронтенд (HTML/CSS/JS).

## Требования
- Python 3.10+.
- CUDA (опционально) — если доступен, модели CLIP/BLIP загрузятся на GPU.
- Установленные системные зависимости для `faiss-cpu`, `opencv-python`, `torch`, `open_clip_torch`.
- Интернет при первом запуске: модели CLIP/BLIP и веса Torch/transformers докачаются автоматически (игнорируются Git'ом).

## Установка
```bash
python -m venv .venv
.venv\Scripts\activate  # Windows
pip install -r requirements.txt
```

## Настройка окружения
Переменные читаются из `.env` (см. пример в корне):
- `MAPS_ROOT` — корень с картами (по умолчанию `maps_root/`).
- `DATA_DIR` — директория для артефактов (`data/`).
- `DB_PATH` — путь к SQLite (`data/maps.db`).
- `INDEX_PATH` — путь к файлу FAISS (`data/vectors_l14_336.faiss`).
- `CLIP_*` — параметры модели (см. `app/config.py`).

## Запуск бэкенда
```bash
uvicorn app.main:app --reload --port 8000
```
UI доступен на `http://localhost:8000`. При старте:
1. Создается БД и таблицы.
2. Загружается/инициализируется FAISS-индекс.
3. Происходит полный перескан каталога карт и перестройка индекса (см. логи).

## Работа с данными и поиском
- Сложите изображения/GIF/видео в `MAPS_ROOT` (поддерживаются: `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.mp4`, `.webm`, `.mkv`).
- Нажмите кнопку «Обновить» в UI или вызовите `POST /api/rescan`, чтобы принудительно пересобрать индекс.
- Поиск (`GET /api/search?q=...&limit=...`) комбинирует косинусное сходство CLIP и легкий текстовый скоринг.
- Файлы/превью: `GET /api/maps/{id}/file`, `GET /api/maps/{id}/thumb`.
- Теги: `POST /api/maps/tags` (добавить для списка ID) и `POST /api/maps/{id}/tags/remove`.

## Структура данных
- `maps_root/` — исходные карты (не версионируются).
- `data/maps.db` — SQLite с метаданными, тегами и путями.
- `data/vectors_l14_336.faiss` + `.ids.npy` — индексы FAISS (кешируются).
- Кеши моделей (`.cache/`, `huggingface/`, веса Torch/OpenCLIP) — локальные файлы, исключены из Git.

## Полезные команды
- Принудительный рескан через API: `curl -X POST http://localhost:8000/api/rescan`.
- Обновление зависимостей: `pip install -r requirements.txt --upgrade`.

## Известные нюансы
- Первое скачивание моделей может занять время и место на диске.
- Для корректных превью видео нужна установленная система кодеков, с которой работает `opencv-python`.
