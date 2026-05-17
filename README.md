# Vehicle Traffic Detection

Репозиторий содержит систему для детекции и анализа транспортного потока по видеопотокам. Проект состоит из нескольких сервисов:

- `frontend` - веб-интерфейс на React/Vite для добавления потоков и просмотра метрик.
- `backend` - FastAPI API для управления потоками, хранения конфигураций и отдачи метрик.
- `worker` - обработчик видеопотоков, который получает кадры, запускает инференс и публикует аннотированное видео.
- `inference-server` и `inference-gateway` - сервисы инференса YOLO и gateway для маршрутизации запросов к моделям.
- `postgres`, `kafka`, `mediamtx` - инфраструктура для хранения данных, обмена метриками и публикации видео.
- `k8s` - манифесты для запуска в Kubernetes.

## Требования

Для локального запуска через Docker нужны:

- Docker и Docker Compose;
- NVIDIA Container Toolkit, если запускаются GPU-сервисы инференса;
- файлы весов моделей в корне этого каталога:
  - `yolo_rgb.pt`;
  - `yolo_ir.pt`.

## Запуск через Docker Compose

Из корня этого каталога выполните:

```bash
docker compose up --build
```

После запуска будут доступны:

- веб-интерфейс: `http://localhost:5173`;
- API backend: `http://localhost:8000`;
- healthcheck API: `http://localhost:8000/api/health`;
- WebRTC MediaMTX: `http://localhost:8889`;
- inference gateway: `http://localhost:9100`.

Остановить сервисы можно командой:

```bash
docker compose down
```

Чтобы также удалить локальный volume PostgreSQL:

```bash
docker compose down -v
```

## Добавление видеопотока

В интерфейсе откройте `http://localhost:5173`, нажмите `Add stream` и загрузите YAML-конфигурацию потока. Примеры лежат в каталоге `examples`:

- `examples/rgb_only_stream.yml` - поток только с RGB-камерой;
- `examples/rgb_thermal_stream.yml` - поток с RGB и thermal-камерами.

Для потока также можно загрузить PNG-маску области обработки. Backend принимает конфигурации через API `POST /api/streams`.

## Локальная разработка

Frontend можно запускать отдельно:

```bash
cd frontend
npm install
npm run dev
```

Backend зависит от PostgreSQL, Kafka и остальных сервисов, поэтому для разработки проще поднимать инфраструктуру через `docker compose`. Основные настройки берутся из переменных окружения, значения по умолчанию описаны в `common/core/config.py`.
