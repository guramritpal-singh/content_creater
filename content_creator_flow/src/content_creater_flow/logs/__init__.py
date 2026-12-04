"""Per-job logging: every log line knows which job it belongs to and lands in that job's job.log."""

from content_creater_flow.logs.context import current_job_id, job_context, job_logger
from content_creater_flow.logs.reader import read_log
from content_creater_flow.logs.setup import LOG_FILE_NAME, add_namespace, configure, set_job_dir_resolver

__all__ = [
    "LOG_FILE_NAME",
    "add_namespace",
    "configure",
    "current_job_id",
    "job_context",
    "job_logger",
    "read_log",
    "set_job_dir_resolver",
]
