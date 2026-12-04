import json
import sys
import time
from urllib.request import Request, urlopen

BASE = "http://localhost:8000"


#отправляем запрос и получаем JSON-ответ
def send(path, method="GET", data=None):
    body = None if data is None else json.dumps(data).encode()
    req = Request(BASE + path, data=body, method=method,
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as response:
        return json.load(response)


#ждём, пока все три экземпляра станут доступны
def wait_for_instances():
    for _ in range(25):
        state = send("/instances")
        if len(state) == 3 and all(item["available"] for item in state):
            return
        time.sleep(1)
    raise RuntimeError("Не все экземпляры доступны")


#проверяем чередование ответов от трёх экземпляров
def check_round_robin():
    wait_for_instances()
    ids = [send("/process")["instance_id"] for _ in range(9)]
    assert len(set(ids)) == 3, ids
    assert ids == ids[:3] * 3, ids
    print("9 запросов Round Robin:", ids)


#проверяем начальное состояние и 30 запросов к счётчику
def check_visits(expected):
    for _ in range(30):
        send("/visits", method="POST")
    values = [send("/visits") for _ in range(3)]
    assert len(set(v["instance_id"] for v in values)) == 3, values
    assert [v["visits"] for v in values] == [expected] * 3, values
    print("GET /visits для трёх экземпляров:", values)


#запускаем нужный сценарий из аргумента команды
def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "round-robin"
    if action == "round-robin":
        check_round_robin()
    elif action == "memory":
        check_visits(10)
    elif action == "db":
        check_visits(30)
    else:
        raise ValueError("Варианты: round-robin, memory, db")
    print("Проверка пройдена")


if __name__ == "__main__":
    main()
