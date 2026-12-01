FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/prices
COPY requirements/base.txt requirements/base.txt
RUN pip install --no-cache-dir -r requirements/base.txt \
    && useradd --create-home appuser \
    && chown appuser:appuser /srv/prices
COPY app app
COPY docker/start.sh docker/start.sh
USER appuser
CMD ["bash", "docker/start.sh"]
