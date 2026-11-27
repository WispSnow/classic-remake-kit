"""Provider-neutral generation backends for remake workbenches (stdlib only)."""

from .base import CAPABILITIES, DEGRADATIONS, Backend, BackendError, Job, RemoteJobFailed, Result
from .runner import load_config, load_jobs, make_backend, run_jobs

__all__ = [
    "CAPABILITIES",
    "DEGRADATIONS",
    "Backend",
    "BackendError",
    "Job",
    "RemoteJobFailed",
    "Result",
    "load_config",
    "load_jobs",
    "make_backend",
    "run_jobs",
]
