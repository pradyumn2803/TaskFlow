
import time

from app.database import SessionLocal
from app.repositories.job_outbox_repository import JobOutboxRepository
from app.queue import enqueue_job


def publish_pending_events(db, enqueue):
    events = JobOutboxRepository.get_unpublished_events(db=db)

    for event in events:
        job_id = event.payload["job_id"]

        enqueue(job_id)

        JobOutboxRepository.mark_published(
            event_id=event.id,
            db=db,
        )


def start_outbox_publisher():
    print("outbox publisher started...")

    while True:
        db = SessionLocal()

        try:
            publish_pending_events(db=db, enqueue=enqueue_job)
        except Exception as e:
            db.rollback()
            print(f"Outbox publishing failed: {e}")
        finally:
            db.close()

        time.sleep(1)


if __name__ == "__main__":
    start_outbox_publisher()
