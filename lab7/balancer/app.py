import os
import threading
import time

import requests
from flask import Flask, jsonify, request, Response

app = Flask(__name__)

#храним все экземпляры, включая временно недоступные
instances = []
for address in os.getenv("INSTANCES", "localhost:5001,localhost:5002,localhost:5003").split(","):
    host, port = address.strip().rsplit(":", 1)
    instances.append({"host": host, "port": int(port), "available": False})
lock = threading.Lock()
request_number = 0


#каждые пять секунд проверяем состояние всех экземпляров
def check_health():
    while True:
        with lock:
            snapshot = [item.copy() for item in instances]
        for item in snapshot:
            try:
                response = requests.get(f"http://{item['host']}:{item['port']}/health", timeout=1)
                available = response.status_code == 200
            except requests.RequestException:
                available = False
            with lock:
                for current in instances:
                    if current['host'] == item['host'] and current['port'] == item['port']:
                        current['available'] = available
        time.sleep(5)


#возвращаем список экземпляров и их состояния
@app.get("/instances")
def get_instances():
    with lock:
        return jsonify([item.copy() for item in instances])


#добавляем новый экземпляр в пул
@app.post("/instances")
def add_instance():
    data = request.get_json(silent=True) or {}
    host = data.get("host")
    try:
        port = int(data.get("port"))
    except (TypeError, ValueError):
        return jsonify(error="Нужен корректный port"), 400
    if not isinstance(host, str) or not host or not 1 <= port <= 65535:
        return jsonify(error="Нужны host и port"), 400
    with lock:
        if any(i['host'] == host and i['port'] == port for i in instances):
            return jsonify(error="Экземпляр уже добавлен"), 409
        instances.append({"host": host, "port": port, "available": False})
    return jsonify(host=host, port=port, available=False), 201


#удаляем экземпляр из списка по адресу
@app.delete("/instances/<host>:<int:port>")
def delete_instance(host, port):
    with lock:
        before = len(instances)
        instances[:] = [i for i in instances if (i['host'], i['port']) != (host, port)]
        if len(instances) == before:
            return jsonify(error="Экземпляр не найден"), 404
    return jsonify(removed=True)


#перенаправляем другие HTTP-запросы по Round Robin
@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def proxy(path):
    global request_number
    with lock:
        active = [item.copy() for item in instances if item['available']]
        if not active:
            return jsonify(error="Нет доступных экземпляров"), 503
        target = active[request_number % len(active)]
        request_number += 1
    url = f"http://{target['host']}:{target['port']}/{path}"
    try:
        result = requests.request(
            request.method, url, params=request.args, data=request.get_data(),
            headers={"Content-Type": request.content_type or "application/json"}, timeout=3,
        )
    except requests.RequestException:
        return jsonify(error="Выбранный экземпляр не ответил"), 502
    return Response(result.content, status=result.status_code,
                    content_type=result.headers.get("Content-Type", "application/json"))


#запускаем проверку в отдельном потоке без режима отладки
if __name__ == "__main__":
    threading.Thread(target=check_health, daemon=True).start()
    app.run(host="0.0.0.0", port=8000, debug=False, threaded=True)
