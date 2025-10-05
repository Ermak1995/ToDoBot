FROM python:3.13-slim

WORKDIR celery/

COPY requirements.txt .

RUN pip install -r requirements.txt

COPY . .

CMD ["celery", "-A", "project", "worker", "-l", "info"]