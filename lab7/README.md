# Лабораторная работа №7 — Масштабирование ПО

Дисциплина «Разработка программных приложений». Реализация по методическому руководству НГТУ НЭТИ, 2026.

## Состав проекта

- `service/app.py` — Flask-сервис, счётчик и периодическая задача.
- `balancer/app.py` — балансировщик Round Robin и проверки `/health`.
- `docker-compose.yml` — PostgreSQL 16, три экземпляра и балансировщик.
- `scripts/check.py` — простой сценарий проверки последовательности и счётчика.

Комментарии в Python ставятся перед логическими блоками, начинаются с `#` и строчной буквы.

## Важно перед началом

Открыть терминал в папке **ЛР7_Масштабирование**. Нужен Docker Engine с поддержкой `docker compose` и Python 3 для проверочного скрипта. Если порт 8000 занят ЛР6, сначала остановить контейнеры ЛР6 командой `docker compose down` из её папки. Контейнеры ЛР7 используют отдельный проект `rpp-lab7` (через `-p`). Не использовать `down -v`, иначе удалится база ЛР7.

Все HTTP-запросы к сервису извне идут **только через localhost:8000**: порты 5001–5003 не опубликованы на компьютере.

## 1. Первый запуск: счётчик в памяти

В терминале Bash (например GitHub Codespaces):

```bash
COUNTER_MODE=memory JOB_ENABLED=0 docker compose -p rpp-lab7 up -d --build --force-recreate
python scripts/check.py round-robin
python scripts/check.py memory
```

После 30 `POST /visits` три чтения `GET /visits` должны вернуть `visits: 10` и разные `instance_id`. Запускать `memory` **только один раз на свежем старте**; повторный запуск добавит ещё 30 посещений.

```bash
curl http://localhost:8000/instances
```

Доступность меняется в течение нескольких секунд, поскольку проверка выполняется каждые 5 секунд.

## 2. Исключение и возвращение экземпляра

```bash
docker compose -p rpp-lab7 stop instance2
sleep 7
curl http://localhost:8000/instances
```

У `instance2` будет `available: false`. Выполнить подряд несколько `curl http://localhost:8000/process`: ответы должны идти от `instance1` и `instance3`. Затем:

```bash
docker compose -p rpp-lab7 start instance2
sleep 7
curl http://localhost:8000/instances
```

Теперь все три доступны. `GET /instances` — служебный маршрут балансировщика, он сам не переадресуется.

Добавление/удаление экземпляра (можно показать на защите; существующие экземпляры сначала удалять не нужно):

```bash
curl -X POST http://localhost:8000/instances -H 'Content-Type: application/json' -d '{"host":"example","port":5004}'
curl -X DELETE http://localhost:8000/instances/example:5004
```

`example` здесь демонстрационный недоступный адрес; если нужен *работающий* четвёртый экземпляр, его надо сначала запустить в сети Docker. После добавления он сначала имеет `available: false`.

## 3. Общая база и значение 30

Пересоздать экземпляры в режиме базы (существующий том PostgreSQL сохраняется):

```bash
COUNTER_MODE=db JOB_ENABLED=1 docker compose -p rpp-lab7 up -d --build --force-recreate
```

Обнулить счётчик **перед** серией из 30 запросов:

```bash
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "UPDATE counters SET value = 0 WHERE name = 'visits';"
python scripts/check.py db
```

Все три `GET /visits` вернут `visits: 30` с разными `instance_id`. После этого проверить сохранность:

```bash
docker compose -p rpp-lab7 restart instance1 instance2 instance3
sleep 7
curl http://localhost:8000/visits
```

Число останется **30**, если дополнительных `POST /visits` не было.

## 4. Периодическая задача и распределённая блокировка

`job_runs.slot` — начало десятисекундного интервала, уникальный ключ; задача каждого экземпляра пытается получить `pg_try_advisory_xact_lock(7001)`, затем проверяет `job_runs` в той же транзакции. Поэтому для одного интервала не может появиться более одной записи. Первый запуск может попасть в середину интервала.

Оставить все три экземпляра работающими на 2 минуты и выполнить:

```bash
sleep 120
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "SELECT slot, instance_id, started_at FROM job_runs ORDER BY slot DESC LIMIT 20;"
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "SELECT slot, COUNT(*) FROM job_runs GROUP BY slot HAVING COUNT(*) > 1;"
```

Второй запрос должен вернуть **0 строк**. Запуск задачи в течение двух минут даёт примерно 12–13 интервалов (на границах могут быть отклонения); важно отсутствие дублей. Если нужны данные именно чистой двухминутной проверки, предварительно очистить только историю задач:

```bash
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "TRUNCATE job_runs;"
```

Для демонстрации переключения определить экземпляр, выполнивший последний запуск:

```bash
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "SELECT instance_id FROM job_runs ORDER BY slot DESC LIMIT 1;"
```

Затем остановить **именно его** (`instance1`/`instance2`/`instance3`):

```bash
docker compose -p rpp-lab7 stop instance1
sleep 25
docker compose -p rpp-lab7 exec -T postgres psql -U lab7 -d lab7 -c "SELECT slot, instance_id FROM job_runs ORDER BY slot DESC LIMIT 8;"
```

В примере остановлен `instance1` — подставить фактический идентификатор. Новые записи должны появляться от работающего экземпляра. Для логов:

```bash
docker compose -p rpp-lab7 logs --tail=40 instance1 instance2 instance3
```

Затем снова запустить остановленный экземпляр:

```bash
docker compose -p rpp-lab7 start instance1
```

## 5. Проверка контейнеров

```bash
docker compose -p rpp-lab7 ps
docker compose -p rpp-lab7 config
```

В `PORTS` опубликован только `8000:8000` у `balancer`. У PostgreSQL есть `healthy`. У экземпляров порты 5001–5003 доступны только внутри сети Docker.

## 6. Как добавить в репозиторий с ЛР6

Не заменять файлы ЛР6! В корне общего репозитория должны лежать две отдельные папки, например:

```
repo/
  lab6/
  lab7/
    service/
    balancer/
    scripts/
    docker-compose.yml
    README.md
```

Скопировать **содержимое** текущей папки в `repo/lab7`. Затем из корня репозитория:

```bash
git status
git add lab7
git commit -m "Add laboratory work 7 - scaling"
git push
```

Если репозиторий уже открыт в Codespaces, он останется **тем же Codespace** и увидит оба каталога. Это нормально: Codespaces — среда разработки для всего репозитория. Однако Docker-проекты и порты могут конфликтовать. Поэтому переходить между папками (`cd lab6` и `cd ../lab7`), запускать `docker compose` отдельно и освобождать порт 8000 перед запуском ЛР7. Нельзя запускать одновременно две лабораторные, если обе публикуют хост-порт 8000. При необходимости изменить внешний порт *только у одной лабораторной* и обращаться к её новому адресу.

Codespaces потребует рабочего Docker / Docker Compose; обычно в стандартном Codespace Docker доступен, но это нужно проверить командами `docker version` и `docker compose version`. Не обещаем работоспособность конкретного Codespace до запуска.

## Скриншоты для отчёта

Снять **реальные** скриншоты: `docker compose ps`, 9 ответов `/process`, `/instances` до и после остановки, три ответа памяти (по 10), три ответа БД (по 30), сохранность 30 после перезапуска, таблица `job_runs` и отсутствие дублей, смена исполнителя после остановки экземпляра. В подготовленном отчёте оставлены места для этих изображений.
