
from types import SimpleNamespace
from datetime import datetime, timezone

from app.models.job import Job, JobStatus
from app.services.job_service import JobService
from app.workers.worker import process_job
from app.workers.exceptions import RetryableJobError, PermanentJobError


def create_job(db_session, key):
    request = SimpleNamespace(
        job_name="Worker Test",
        description="Testing worker",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key=key,
    )
    return JobService.create_job_service(db_session, request)


def test_worker_successful_execution(db_session, monkeypatch):
    job = create_job(db_session, "worker-test-001")

    monkeypatch.setattr(
        "app.workers.worker.execute_job",
        lambda *args: None,
    )

    result = process_job(job.id, db_session, max_retries=3)

    db_session.refresh(job)

    assert result is True
    assert job.status == JobStatus.SUCCESS
    assert job.attempt_count == 1


def test_worker_retryable_failure_schedules_retry(db_session, monkeypatch):
    job = create_job(db_session, "worker-test-002")

    monkeypatch.setattr(
        "app.workers.worker.execute_job",
        lambda *args: (_ for _ in ()).throw(
            RetryableJobError("Temporary failure")
        ),
    )

    retry_time = datetime.now(timezone.utc)

    monkeypatch.setattr(
        "app.workers.worker.calculate_retry_time",
        lambda attempt_count: retry_time,
    )

    result = process_job(job.id, db_session, max_retries=3)

    db_session.refresh(job)

    assert result is True
    assert job.status == JobStatus.PENDING
    assert job.next_retry_at == retry_time
    assert job.attempt_count == 1


def test_worker_permanent_failure_marks_job_failed(db_session, monkeypatch):
    job = create_job(db_session, "worker-test-003")

    monkeypatch.setattr(
        "app.workers.worker.execute_job",
        lambda *args: (_ for _ in ()).throw(
            PermanentJobError("Invalid report request")
        ),
    )

    result = process_job(job.id, db_session, max_retries=3)

    db_session.refresh(job)

    assert result is True
    assert job.status == JobStatus.FAILED
    assert job.error == "Invalid report request"


def test_worker_max_retries_marks_job_failed(db_session, monkeypatch):
    job = create_job(db_session, "worker-test-004")

    monkeypatch.setattr(
        "app.workers.worker.execute_job",
        lambda *args: (_ for _ in ()).throw(
            RetryableJobError("Temporary failure")
        ),
    )

    result = process_job(job.id, db_session, max_retries=1)

    db_session.refresh(job)

    assert result is True
    assert job.status == JobStatus.FAILED
    assert job.attempt_count == 1


def test_worker_does_not_execute_unclaimed_job(db_session, monkeypatch):
    job = create_job(db_session, "worker-test-005")

    # Claim the job before the worker receives it.
    JobService.claim_job(job.id, db_session)

    executed = []

    monkeypatch.setattr(
        "app.workers.worker.execute_job",
        lambda *args: executed.append(True),
    )

    result = process_job(job.id, db_session, max_retries=3)

    assert result is False
    assert executed == []
