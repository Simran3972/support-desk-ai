FROM python:3.12-slim
WORKDIR /srv
ENV SENTENCE_TRANSFORMERS_HOME=/srv/data/models
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /srv/data/chroma /srv/data/models
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# apply migrations, load demo data (safe to repeat), then start the API
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
