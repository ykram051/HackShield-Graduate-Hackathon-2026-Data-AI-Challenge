"""Run independent claims concurrently and return results in input order."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import perf_counter


class RetryableWorkerError(RuntimeError):
    """An explicitly classified temporary worker failure."""


@dataclass(frozen=True)
class JobResult:
    value: object
    attempts: int
    elapsed_ms: float
    errors: tuple[dict, ...]


def run_jobs(jobs, worker, *, workers=1):
    """Retry a temporary failure once. Report an exhausted or permanent failure."""
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")

    def run(job):
        started = perf_counter()
        errors = []
        value = None
        for attempt in (1, 2):
            try:
                value = worker(job)
                break
            except Exception as exc:
                retryable = isinstance(exc, RetryableWorkerError)
                errors.append({"type": type(exc).__name__, "message": str(exc), "retryable": retryable})
                if not retryable:
                    break
        return JobResult(value, attempt, (perf_counter() - started) * 1000, tuple(errors))

    if workers == 1:
        return [run(job) for job in jobs]
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="vericlaim") as pool:
        return list(pool.map(run, jobs))
