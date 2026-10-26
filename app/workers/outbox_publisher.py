import time
from app.database import SessionLocal
from app.repositories.job_outbox_repository import JobOutboxRepository
from app.queue import enqueue_job

def start_outbox_publisher():
    print("outbox publisher started...")

    while True:
        db = SessionLocal()
        try:
            events = JobOutboxRepository.get_unpublished_events(db=db)

            for event in events:
                try:
                    job_id = event.payload["job_id"]
                    enqueue_job(job_id)
                    JobOutboxRepository.mark_published(event_id=event.id,db=db)
                    print(
                        f"Published outbox event {event.id} "
                        f"for job {job_id}"
                    )

                except Exception as e:
                    print(f"exception occured for {event.id} for jobid: {job_id}")
                    raise e
        finally:
            db.close()

        time.sleep(1)

if __name__ == "__main__":
    start_outbox_publisher()


