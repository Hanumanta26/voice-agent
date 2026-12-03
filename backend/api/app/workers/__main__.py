"""Run the background job worker: `python -m app.workers` (same as `arq app.workers.jobs.WorkerSettings`)."""

import signal

from arq.worker import run_worker

from app.workers.jobs import WorkerSettings

if __name__ == "__main__":
    if not hasattr(signal, "SIGUSR1"):
        # Windows (local development): arq's shutdown names SIGUSR1, which Windows lacks. Linux is unaffected.
        signal.SIGUSR1 = signal.SIGTERM  # type: ignore[attr-defined,misc]
    run_worker(WorkerSettings)  # type: ignore[arg-type]
