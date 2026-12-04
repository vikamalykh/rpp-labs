import os
import threading
import time

import psycopg
from flask import Flask, jsonify

app = Flask(__name__)
INSTANCE_ID = os.getenv("INSTANCE_ID", "instance1")
PORT = int(os.getenv("PORT", "5001"))
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://lab7:lab7@localhost:5432/lab7")
COUNTER_MODE = os.getenv("COUNTER_MODE", "db")
JOB_ENABLED = os.getenv("JOB_ENABLED", "1") == "1"
visits = 0
visits_lock = threading.Lock()


#создаём таблицы и начальную запись счётчика в общей базе
def prepare_database():
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL)")
            cursor.execute("INSERT INTO counters (name, value) VALUES ('visits', 0) ON CONFLICT (name) DO NOTHING")
            cursor.execute("CREATE TABLE IF NOT EXISTS job_runs (slot BIGINT PRIMARY KEY, instance_id TEXT NOT NULL, started_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")


#выполняем периодическую задачу не чаще одного раза за десять секунд
def job_loop():
    while True:
        slot = int(time.time()) // 10 * 10
        try:
            with psycopg.connect(DATABASE_URL) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_xact_lock(7001)")
                    if not cursor.fetchone()[0]:
                        print(f"{INSTANCE_ID}: блокировка занята, запуск пропущен", flush=True)
                    else:
                        cursor.execute("SELECT 1 FROM job_runs WHERE slot = %s", (slot,))
                        if cursor.fetchone():
                            print(f"{INSTANCE_ID}: интервал {slot} уже обработан", flush=True)
                        else:
                            cursor.execute(
                                "INSERT INTO job_runs (slot, instance_id) VALUES (%s, %s)",
                                (slot, INSTANCE_ID),
                            )
                            print(f"{INSTANCE_ID}: задача выполнена, интервал {slot}", flush=True)
        except psycopg.Error as error:
            print(f"{INSTANCE_ID}: ошибка фоновой задачи: {error}", flush=True)
        time.sleep(10)


#показываем идентификатор и работоспособность экземпляра
@app.get("/health")
def health():
    return jsonify(status="ok", instance_id=INSTANCE_ID)


#показываем экземпляр, обработавший запрос
@app.get("/process")
def process():
    return jsonify(instance_id=INSTANCE_ID)


#увеличиваем счётчик в памяти либо одним запросом в PostgreSQL
@app.post("/visits")
def add_visit():
    global visits
    if COUNTER_MODE == "memory":
        with visits_lock:
            visits += 1
            count = visits
    else:
        with psycopg.connect(DATABASE_URL) as connection:
            with connection.cursor() as cursor:
                cursor.execute("UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value")
                count = cursor.fetchone()[0]
    return jsonify(instance_id=INSTANCE_ID, visits=count)


#получаем значение счётчика из выбранного хранилища
@app.get("/visits")
def get_visits():
    if COUNTER_MODE == "memory":
        with visits_lock:
            count = visits
    else:
        with psycopg.connect(DATABASE_URL) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT value FROM counters WHERE name = 'visits'")
                count = cursor.fetchone()[0]
    return jsonify(instance_id=INSTANCE_ID, visits=count)


#запускаем фоновую задачу только в режиме общей базы
if __name__ == "__main__":
    if COUNTER_MODE == "db":
        prepare_database()
        if JOB_ENABLED:
            threading.Thread(target=job_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
