"""Run the ordinary durable worker state machine using recording-only adapters."""


def work(stop):
    from awcenter.job_executors import resolve_worker_executor
    from django.db import connections, close_old_connections
    from jobs.execution import remove_worker
    from jobs.worker import claim_next_job, execute_claimed_job
    worker = 'doors-worker:atlas-demo'
    try:
        while not stop.is_set():
            close_old_connections()
            job = claim_next_job(worker)
            if job:
                execute_claimed_job(job, resolve_worker_executor)
            stop.wait(.3)
    finally:
        remove_worker(worker)
        connections.close_all()
