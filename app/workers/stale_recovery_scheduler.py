
import os
import time

from dotenv import load_dotenv

from app.database import SessionLocal
from app.repositories.job_repository import JobRepository

load_dotenv()

MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))
STALE_CHECK_INTERVAL = int(os.getenv("STALE_CHECK_INTERVAL", "60"))


def start_stale_recovery_scheduler():
    print("Stale recovery scheduler started...")

    while True:
        db = SessionLocal()

        try:
            stale_jobs = JobRepository.get_stale_running_jobs(db)

            if stale_jobs:
                print(f"Found {len(stale_jobs)} stale jobs")

            for job in stale_jobs:
                recovered = JobRepository.recover_stale_job(
                    db=db,
                    job_id=job.id,
                    max_retries=MAX_RETRIES
                )

                if recovered:
                    print(f"Recovered stale job: {job.id}")
                else:
                    print(f"Job was no longer stale: {job.id}")

        except Exception as e:
            db.rollback()
            print(f"Stale recovery error: {e}")

        finally:
            db.close()

        time.sleep(STALE_CHECK_INTERVAL)


if __name__ == "__main__":
    start_stale_recovery_scheduler()
