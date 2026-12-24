import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from time import perf_counter
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

#задаём цены и храним заказы в памяти
app = FastAPI(title="Кофейня")
prices = {"espresso": 150, "cappuccino": 220, "tea": 120}
orders = {}


#проверяем напиток и количество порций
class OrderInput(BaseModel):
    drink: Literal["espresso", "cappuccino", "tea"]
    quantity: int = Field(ge=1, le=10, strict=True)


#формируем одну строку JSON для каждого события
class JsonFormatter(logging.Formatter):
    #добавляем время, уровень, название события и номер заказа
    def format(self, record):
        timestamp = datetime.fromtimestamp(record.created, timezone.utc)
        return json.dumps({
            "timestamp": timestamp.isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "order_id": record.order_id,
        }, ensure_ascii=False)


#направляем логи событий в stdout
logger = logging.getLogger("coffee")
logger.setLevel(logging.INFO)
logger.propagate = False
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logger.addHandler(handler)

#объявляем технические метрики и метрики заказов
http_requests = Counter(
    "http_requests_total", "Число HTTP-запросов", ["method", "path", "status"]
)
http_duration = Histogram(
    "http_request_duration_seconds", "Длительность HTTP-запросов", ["method", "path"]
)
orders_created = Counter(
    "orders_created_total", "Число созданных заказов", ["drink"]
)
orders_in_progress = Gauge("orders_in_progress", "Число заказов в работе")


#учитываем статус и время запроса по шаблону маршрута
@app.middleware("http")
async def measure_request(request: Request, call_next):
    if request.url.path in ("/metrics", "/health"):
        return await call_next(request)

    started = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        http_requests.labels(request.method, path, status).inc()
        http_duration.labels(request.method, path).observe(perf_counter() - started)


#создаём номер заказа и имитируем успешную оплату за 200 мс
@app.post("/orders", status_code=201)
async def create_order(data: OrderInput):
    order_id = str(uuid4())
    await asyncio.sleep(0.2)

    #сохраняем оплаченный заказ и обновляем метрики
    order = {
        "id": order_id,
        "drink": data.drink,
        "quantity": data.quantity,
        "total": prices[data.drink] * data.quantity,
        "status": "in_progress",
    }
    orders[order_id] = order
    orders_created.labels(data.drink).inc()
    orders_in_progress.inc()
    logger.info("order_created", extra={"order_id": order_id})
    return order


#завершаем заказ и уменьшаем число заказов в работе
@app.post("/orders/{order_id}/complete")
async def complete_order(order_id: str):
    order = orders.get(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order["status"] == "completed":
        raise HTTPException(status_code=409, detail="Заказ уже выполнен")
    order["status"] = "completed"
    orders_in_progress.dec()
    logger.info("order_completed", extra={"order_id": order_id})
    return order


#проверяем доступность сервиса
@app.get("/health")
async def health():
    return {"status": "ok"}


#возвращаем метрики для Prometheus
@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
