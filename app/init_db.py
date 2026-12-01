from app.config import Settings
from app.repository import create_repository


# Create the initial schema before launching the API and worker.
def main() -> None:
    repository = create_repository(Settings())
    try:
        repository.initialize()
    finally:
        repository.engine.dispose()


if __name__ == "__main__":
    main()
