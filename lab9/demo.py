import argparse
import json
from time import sleep
from urllib.request import Request, urlopen


#отправляем POST и печатаем код ответа и содержимое заказа
def post(path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(
        f"http://localhost:8000{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        order = json.load(response)
        print(f"POST {path}  {response.status}  {json.dumps(order)}", flush=True)
        return order


#создаём пять заказов и завершаем первые три
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pause", type=float, default=0, help="Пауза между запросами, с")
    args = parser.parse_args()
    created = []
    for drink, quantity in [("espresso", 2), ("cappuccino", 1), ("tea", 3),
                            ("espresso", 1), ("tea", 2)]:
        created.append(post("/orders", {"drink": drink, "quantity": quantity}))
        sleep(args.pause)

    for order in created[:3]:
        post(f"/orders/{order['id']}/complete")
        sleep(args.pause)

    print(f"UUID первого выполненного заказа: {created[0]['id']}")


#запускаем демонстрацию из терминала
if __name__ == "__main__":
    main()
