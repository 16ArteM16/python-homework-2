FROM python:3.12-slim
WORKDIR /code
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY seed.py ./seed.py
COPY tests ./tests
COPY client.py ./client.py
ENV DATABASE_URL=sqlite:////data/app.db RESULT_DIR=/data/results REDIS_URL=redis://redis:6379/0
