from sqlalchemy.orm import Session
from app.models.job import Job
from app.repositories.job_repository import JobRepository
from app.queue import enqueue_job
from uuid import UUID
from datetime import datetime,timedelta, timezone
from app.models.job import JobStatus
from app.models.job_outbox import JobOutbox
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select


class JobService:

    @staticmethod
    def create_job_service(db:Session,job) -> Job:

        if job.idempotency_key:
            existing_job=db.scalar(
                select(Job).where(
                    Job.idempotency_key == job.idempotency_key
                )
            )

            if existing_job:
                return existing_job
        try:

            new_job = Job(
                job_name = job.job_name,
                description = job.description,
                job_type = job.job_type,
                payload = job.payload,
                status = JobStatus.QUEUED,
                idempotency_key = job.idempotency_key
            )

            new_job= JobRepository.create(job=new_job,db=db)

            outbox_event = JobOutbox(
                job_id=new_job.id,
                event_type="JOB_CREATED",
                payload={
                    "job_id":str(new_job.id),
                },
            )

            db.add(outbox_event)
            db.commit()
            db.refresh(new_job)

            return new_job

        except IntegrityError:
            db.rollback()
            if job.idempotency_key:
                existing_job=db.scalar(
                    select(Job).where(
                        Job.idempotency_key == job.idempotency_key
                    )
                )

                if existing_job:
                    return existing_job
            raise

    @staticmethod
    def get_job_service(job_id,db)->Job:
        return JobRepository.get_job(job_id=job_id,db=db)

    @staticmethod
    def fetch_all_jobs_service(db)->Job:
        return JobRepository.get_jobs(db=db)

    @staticmethod
    def claim_job(job_id:UUID,db:Session)->bool:
        return JobRepository.claim_job(job_id=job_id,db=db)

    @staticmethod
    def mark_success(job_id:UUID,db:Session)->None:
        JobRepository.mark_success(job_id=job_id,db=db)

    @staticmethod
    def mark_fail(job_id:UUID,error:str,db:Session)->None:
        JobRepository.mark_fail(job_id=job_id,error=error,db=db)

    @staticmethod
    def retry_job(job_id:UUID,next_retry_at:datetime, db:Session)->None:
        JobRepository.retry_job(job_id=job_id,next_retry_at=next_retry_at, db=db)

    @staticmethod
    def get_due_retry_jobs(db:Session)->list[Job]:
        return JobRepository.get_due_retry_jobs(db=db)

    @staticmethod
    def claim_due_retry_jobs(job_id:UUID,db:Session)->bool:
        return JobRepository.claim_retry_due_job(db=db,job_id=job_id)

    @staticmethod
    def recover_stale_job(
        db: Session,
        job_id: UUID,
        max_retries: int,
    ) -> bool:
        
        timeout = datetime.now(timezone.utc) - timedelta(minutes=5)

        job = db.get(Job, job_id)

        if (
            not job
            or job.status != JobStatus.RUNNING
            or job.started_at is None
            or job.started_at >= timeout
        ):
            return False

        if job.attempt_count >= max_retries:
            JobService.mark_fail(
                job_id=job_id,
                db=db,
                error="Worker timed out; maximum attempts reached",
            )
            return True

        job.status = JobStatus.PENDING
        job.started_at = None
        job.error = "Worker timed out; job scheduled for recovery"
        job.next_retry_at = datetime.now(timezone.utc)

        db.commit()
        return True
    
