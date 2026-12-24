FROM python:3.12-slim

#устанавливаем зависимости сервиса
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

#запускаем один процесс приложения с выводом логов без буферизации
ENV PYTHONUNBUFFERED=1
COPY app.py demo.py .
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
