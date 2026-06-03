from __future__ import annotations

from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler


class ApschedulerJobScheduler:
    """Thin adapter satisfying the JobScheduler protocol."""

    def __init__(self) -> None:
        self._sched = BackgroundScheduler()
        self._sched.start()

    def add_job(self, job_id: str, func: Callable[[], None], seconds: int) -> None:
        self._sched.add_job(
            func,
            "interval",
            seconds=seconds,
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    def pause_job(self, job_id: str) -> None:
        self._sched.pause_job(job_id)

    def resume_job(self, job_id: str) -> None:
        self._sched.resume_job(job_id)

    def remove_job(self, job_id: str) -> None:
        try:
            self._sched.remove_job(job_id)
        except Exception:
            pass

    def has_job(self, job_id: str) -> bool:
        return self._sched.get_job(job_id) is not None

    def shutdown(self) -> None:
        self._sched.shutdown(wait=False)
