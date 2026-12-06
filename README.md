# TaskFlow – Distributed Job Processing Platform

TaskFlow is a Python-based distributed job processing platform that enables asynchronous execution of background jobs. It uses FastAPI for REST APIs, PostgreSQL for persistent storage, Redis for job queuing, and independent worker processes for job execution.

The project demonstrates distributed job processing concepts such as atomic job claiming, the transactional outbox pattern, idempotency, retry scheduling, stale-job recovery, and Docker-based deployment.

## Key Features

- **REST API:** Create jobs and retrieve job details.
- **Asynchronous Processing:** Execute background jobs using independent workers.
- **PostgreSQL Persistence:** Store job information, execution status, and outbox events.
- **Redis Queue:** Distribute job IDs to workers.
- **Transactional Outbox Pattern:** Persist job creation and its corresponding event in the same database transaction.
- **Atomic Job Claiming:** Prevent multiple workers from successfully claiming the same queued job.
- **Idempotent Job Creation:** Prevent duplicate job creation using optional idempotency keys.
- **Automatic Retry Mechanism:** Retry failed jobs using exponential backoff.
- **Stale Job Recovery:** Detect and recover jobs stuck in the RUNNING state.
- **Automated Testing:** Test job creation, worker execution, retries, stale recovery, and outbox publishing.
- **Docker Compose:** Run the complete application infrastructure using containers.

## Architecture

```text
                    Client
                      |
                      v
                 FastAPI API
                      |
                      v
                 Job Service
                      |
                      v
                  PostgreSQL
                 /          \
                /            \
          Jobs Table      Outbox Table
                              |
                              v
                       Outbox Publisher
                              |
                              v
                            Redis
                              |
                              v
                            Worker
                              |
                              v
                        Job Dispatcher
                              |
                              v
                         Job Handler
                              |
                              v
                         PostgreSQL


       Retry Scheduler ---------> PostgreSQL

       Stale Recovery Scheduler -> PostgreSQL
```

### Job Processing Workflow

1. A client submits a job through the FastAPI REST API.
2. The job record and corresponding outbox event are stored in PostgreSQL within the same transaction.
3. The Outbox Publisher retrieves unpublished events.
4. The publisher pushes the job ID into the Redis queue.
5. A worker retrieves the job ID from Redis.
6. The worker atomically claims the job by changing its status from QUEUED to RUNNING.
7. The Job Dispatcher identifies the appropriate handler based on the job type.
8. The handler executes the job.
9. The worker updates the job status to SUCCESS or FAILED.
10. If a retryable error occurs, the job is scheduled for another attempt.

## Technology Stack

| Category | Technology |
|---|---|
| Language | Python 3.12 |
| Backend Framework | FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| Message Queue | Redis |
| Data Validation | Pydantic |
| ASGI Server | Uvicorn |
| Testing | Pytest |
| Containerization | Docker |
| Container Orchestration | Docker Compose |

## Project Structure

```text
taskflow/
│
├── app/
│   ├── main.py
│   ├── database.py
│   ├── redis.py
│   ├── queue.py
│   │
│   ├── models/
│   │
│   ├── repositories/
│   │
│   ├── services/
│   │
│   └── workers/
│       ├── worker.py
│       ├── retry.py
│       ├── retry_scheduler.py
│       ├── outbox_publisher.py
│       ├── stale_recovery_scheduler.py
│       │
│       └── handlers/
│
├── migrations/
│
├── reports/
│
├── tests/
│
├── alembic.ini
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## Core Components

### 1. Job Management API

Built using FastAPI, the API provides endpoints for creating and retrieving jobs.

**Available Endpoints**

| Method | Endpoint | Description |
|---|---|---|
| POST | `/jobs` | Create a new job |
| GET | `/jobs` | Retrieve all jobs |
| GET | `/jobs/{job_id}` | Retrieve a specific job |

### 2. Transactional Outbox Pattern

The transactional outbox pattern ensures that job creation and event creation happen within the same PostgreSQL transaction.

Instead of directly publishing a job to Redis during API execution:

1. Create the job record.
2. Create an outbox event.
3. Commit both records in one transaction.
4. Let the Outbox Publisher publish pending events to Redis.

This prevents a job from being committed without its corresponding outbox event.

The publisher provides at-least-once delivery. Duplicate messages are possible if publishing succeeds but the database is not updated before a failure occurs.

### 3. Worker Processing

Workers continuously listen to Redis for incoming job IDs.

The worker:

- Retrieves a job ID.
- Attempts to claim the job atomically.
- Fetches the job details from PostgreSQL.
- Dispatches the job to the appropriate handler.
- Updates the job execution status.

Atomic claiming ensures that only one worker can successfully claim a queued job at a time.

### 4. Retry Mechanism

TaskFlow supports automatic retries for retryable failures.

The retry mechanism uses exponential backoff to calculate the next retry time.

For example:

- First retry: 5 seconds
- Second retry: 10 seconds
- Third retry: 20 seconds

The actual delay depends on the configured base delay.

When a job fails with a retryable error:

1. The worker checks the attempt count.
2. If attempts remain, it calculates the next retry time.
3. The job moves to PENDING.
4. The Retry Scheduler identifies due jobs.
5. The job moves back to QUEUED.
6. A new outbox event is created for publishing.

If the maximum retry count is reached, the job is marked FAILED.

### 5. Stale Job Recovery

The Stale Recovery Scheduler periodically checks for jobs that remain in RUNNING beyond the configured timeout.

If a worker crashes or stops processing unexpectedly, the scheduler:

- Identifies stale jobs.
- Checks the remaining retry attempts.
- Moves eligible jobs to PENDING for retry.
- Marks jobs as FAILED when the retry limit has been reached.

This helps recover jobs that were interrupted during execution.

### 6. Idempotency

TaskFlow supports optional idempotency keys during job creation.

When a client submits another request with an existing idempotency key, the service returns the existing job instead of creating a duplicate.

This helps prevent duplicate job records caused by repeated API requests.

Atomic job claiming and idempotent job creation do not guarantee exactly-once execution of external side effects. Job handlers should also be designed to handle duplicate execution safely.

## Job Lifecycle

TaskFlow uses the following job statuses:

| Status | Description |
|---|---|
| QUEUED | Job is waiting to be picked up by a worker. |
| RUNNING | Job is currently being processed. |
| PENDING | Job is waiting for its scheduled retry. |
| SUCCESS | Job completed successfully. |
| FAILED | Job failed permanently or exhausted its retry attempts. |

## Docker Deployment

TaskFlow uses Docker Compose to run all application components.

### Prerequisites

- Docker Desktop
- Docker Compose

### Start the Application

Build and start all services:

```bash
docker compose up --build -d
```

### Check Running Containers

```bash
docker compose ps
```

### View Application Logs

```bash
docker compose logs -f
```

### Access API Documentation

Once the application is running:

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs

### Stop the Application

```bash
docker compose down
```

Docker Compose uses persistent volumes for PostgreSQL data and generated reports.

To remove containers and volumes:

```bash
docker compose down -v
```

**Warning:** This also deletes persisted database and report data.

## Environment Configuration

The application uses environment variables for configuration.

| Variable | Description |
|---|---|
| DATABASE_URL | PostgreSQL connection URL |
| REDIS_HOST | Redis hostname |
| REDIS_PORT | Redis port |
| MAX_RETRIES | Maximum retry attempts |
| BASE_DELAY_SECONDS | Base delay for exponential backoff |
| STALE_CHECK_INTERVAL | Stale recovery checking interval |

Docker Compose configures the database and Redis connection details for the containers.

Keep environment-specific credentials and secrets out of version control.

## API Usage

### Create a Job

**POST /jobs**

Example request:

```json
{
  "job_name": "Generate Report",
  "description": "Generate a sample financial report",
  "job_type": "GENERATE_REPORT",
  "payload": {
    "amount": 50000
  },
  "idempotency_key": "report-001"
}
```

Example response:

```json
{
  "job_id": "7b3e248f-f68d-47f9-a782-4050163aa7c5",
  "job_name": "Generate Report",
  "description": "Generate a sample financial report",
  "job_type": "GENERATE_REPORT",
  "payload": {
    "amount": 50000
  },
  "status": "SUCCESS",
  "attempt_count": 1
}
```

### Retrieve a Job

**GET /jobs/{job_id}**

Returns the details and current execution status of a specific job.

### Retrieve All Jobs

**GET /jobs**

Returns all available jobs.

## Testing

TaskFlow uses Pytest for automated testing.

The current test suite contains 18 passing tests.

Run tests using:

```bash
pytest -v
```

### Test Coverage

- Job creation and idempotency.
- Atomic job claiming.
- Retry scheduling.
- Maximum retry handling.
- Stale job detection and recovery.
- Outbox event publishing.
- Worker successful execution.
- Worker retryable failures.
- Worker permanent failures.
- Prevention of duplicate job execution after a failed claim.

The tests use a separate PostgreSQL test database and mocked dependencies where appropriate.

## Design Considerations

- PostgreSQL acts as the source of truth for job state.
- Redis stores job IDs rather than complete job payloads.
- The transactional outbox pattern provides reliable event publication with at-least-once delivery.
- Atomic database updates protect job claiming against concurrent workers.
- Retry scheduling uses exponential backoff.
- Stale recovery handles interrupted job execution.
- Idempotency helps prevent duplicate job creation.
- External side effects require additional idempotency protection because exactly-once execution is not guaranteed.

## Future Improvements

- Structured logging and centralized monitoring.
- Metrics for job execution time, queue depth, retries, and failures.
- Authentication and authorization for API endpoints.
- Pagination and filtering for job retrieval.
- More comprehensive integration and concurrency testing.
- Distributed report storage using object storage.
- Improved observability and alerting.

## License

Add an appropriate license before distributing this project publicly.
