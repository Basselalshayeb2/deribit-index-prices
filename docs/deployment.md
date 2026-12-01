# Deployment with Docker Compose

GitHub Actions runs lint, tests and a Compose smoke test. After those checks pass on the `main` branch, it publishes the app image to GitHub Container Registry with two tags, `latest` and the full Git commit SHA. The image is built for Linux x86-64. The PostgreSQL service uses the official PostgreSQL image and a named volume.

## Run the published image

On a Linux x86-64 host with Docker and Compose v2:

```bash
git clone https://github.com/Basselalshayeb2/deribit-index-prices.git
cd deribit-index-prices
cp .env.example .env
```

Set a strong `POSTGRES_PASSWORD` in `.env` before starting a fresh database. Set `APP_IMAGE` in the same file. Use a full commit SHA tag to pin a deployment.

```dotenv
APP_IMAGE=ghcr.io/basselalshayeb2/deribit-index-prices:latest
```

```bash
docker compose pull
docker compose up -d --no-build --wait
docker compose ps
docker compose logs -f app
```

The API binds to loopback on port 8000 by default. From the host, open Swagger at `http://localhost:8000/docs` or run:

```bash
curl -fsS 'http://127.0.0.1:8000/prices?ticker=btc_usd&limit=1'
```

Keep a single app instance so only one Beat scheduler publishes tasks. For remote access, configure your host's HTTPS reverse proxy to forward requests to the loopback port. The host needs outbound access to Deribit. For an update or rollback, change the image tag, pull the image, and rerun `docker compose up -d --no-build --wait`. The database volume is retained across application updates.
