FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV COMMAND_CENTER_HOST=0.0.0.0
ENV COMMAND_CENTER_DATA_DIR=/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py README.md ./
COPY src ./src

RUN mkdir -p /data

EXPOSE 8876

CMD ["python3", "app.py"]
