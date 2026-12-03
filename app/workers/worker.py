
from uuid import UUID
import os

from dotenv import load_dotenv

from app.redis import redis_client
from app.queue import QUEUE_NAME
from app.database import SessionLocal
from app.models.job import Job
from app.services.job_service import JobService
from app.workers.handlers.dispatcher import execute_job
from app.workers.exceptions import RetryableJobError, PermanentJobError
from app.workers.retry import calculate_retry_time

load_dotenv()

MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))


def process_job(job_id: UUID, db, max_retries: int = MAX_RETRIES) -> bool:
    claimed = JobService.claim_job(job_id=job_id, db=db)

    if not claimed:
        print(f"Job already claimed or not eligible: {job_id}")
        return False

    job = db.get(Job, job_id)

    if not job:
        raise ValueError(f"Job not found: {job_id}")

    try:
        execute_job(job.job_type, job.id, job.payload)

        JobService.mark_success(job_id=job_id, db=db)
        print(f"Job {job_id} completed successfully")

    except RetryableJobError as e:
        if job.attempt_count < max_retries:
            next_retry_at = calculate_retry_time(
                attempt_count=job.attempt_count
            )
            JobService.retry_job(
                job_id=job_id,
                db=db,
                next_retry_at=next_retry_at,
            )
            print(f"Job {job_id} scheduled for retry: {e}")
        else:
            JobService.mark_fail(job_id=job_id, error=str(e), db=db)
            print(f"Job {job_id} reached maximum attempts")

    except PermanentJobError as e:
        JobService.mark_fail(job_id=job_id, error=str(e), db=db)
        print(f"Job {job_id} permanently failed: {e}")

    except Exception as e:
        JobService.mark_fail(job_id=job_id, error=str(e), db=db)
        print(f"Job {job_id} failed: {e}")

    return True


def start_worker():
    print("Worker started...")

    while True:
        result = redis_client.brpop(QUEUE_NAME)

        if result is None:
            continue

        _, raw_job_id = result
        db = SessionLocal()

        try:
            job_id = UUID(raw_job_id)
            process_job(job_id=job_id, db=db)
        except ValueError as e:
            print(f"Invalid job ID received: {e}")
        except Exception as e:
            db.rollback()
            print(f"Worker error: {e}")
        finally:
            db.close()


if __name__ == "__main__":
    start_worker()
