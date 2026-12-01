import logging

from celery import Celery
from celery.schedules import crontab
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.deribit import DeribitClient, DeribitError
from app.repository import create_repository
from app.service import CollectPrices


# Wire the scheduler and worker to the same PostgreSQL service.
def create_worker() -> Celery:
    settings = Settings()
    broker_url = "sqla+" + settings.database_url().render_as_string(hide_password=False)
    worker = Celery("prices", broker=broker_url)
    worker.conf.update(
        timezone="UTC",
        task_ignore_result=True,
        worker_enable_remote_control=False,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"pool_pre_ping": True},
        beat_schedule={
            "collect-index-prices": {
                "task": "prices.collect",
                "schedule": crontab(),
                "options": {"expires": 55},
            },
        },
    )
    repository = create_repository(settings)
    client = DeribitClient(settings.deribit_url, settings.deribit_timeout)
    collector = CollectPrices(client, repository)

    # Retry bounded upstream or connection failures and log each successful write.
    @worker.task(name="prices.collect", bind=True, max_retries=1)
    def collect(task) -> None:
        try:
            saved = collector.run()
        except (DeribitError, OperationalError) as exc:
            raise task.retry(exc=exc, countdown=5, expires=25) from exc
        logging.getLogger(__name__).info("Saved %s price observations", saved)

    return worker


# Start the single worker and embedded Beat scheduler.
def main() -> None:
    create_worker().worker_main([
        "worker", "--pool=solo", "--concurrency=1", "--beat", "--loglevel=INFO",
    ])


if __name__ == "__main__":
    main()
