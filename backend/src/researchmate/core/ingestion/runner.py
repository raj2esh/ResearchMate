"""Run the PDF parser in a separate, resource-limited process.

Limits: address space (RLIMIT_AS), CPU seconds (RLIMIT_CPU), no file writes (RLIMIT_FSIZE=0), few open files,
no core dumps, wall-clock timeout with kill of the whole process group, empty environment (no secrets),
isolated interpreter (-I), temporary working directory.
Network isolation is not enforced by the OS here (unprivileged namespaces are restricted on Ubuntu); the parser
code path performs no network access. Container-level isolation is added at deployment (Phase 9).
"""

from __future__ import annotations

import json
import os
import resource
import signal
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from researchmate.core.ingestion.models import ParsedDocument

MAX_STDOUT_BYTES = 64 * 1024 * 1024


class SandboxError(Exception):
    """Parser process failed (timeout, crash, memory). May be retried."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Rejected:
    code: str
    message: str


def _limits(memory_mb: int, cpu_s: int) -> None:  # runs in the child before exec
    os.setsid()
    mem = memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))


def default_command(max_pages: int) -> list[str]:
    return [sys.executable, "-I", "-m", "researchmate.core.ingestion.sandbox", str(max_pages)]


def run_sandboxed(
    data: bytes,
    *,
    timeout_s: int,
    memory_mb: int,
    max_pages: int,
    command: Sequence[str] | None = None,
) -> ParsedDocument | Rejected:
    """Return the parsed document, or Rejected for deterministic input problems. Raises SandboxError otherwise."""
    cmd = list(command) if command is not None else default_command(max_pages)
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONHASHSEED": "0"}
    with tempfile.TemporaryDirectory(prefix="rm-parse-") as workdir:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=workdir,
            env=env,
            preexec_fn=lambda: _limits(memory_mb, timeout_s),  # noqa: PLW1509
            close_fds=True,
        )
        try:
            stdout, stderr = proc.communicate(input=data, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise SandboxError("parse_timeout", f"Parsing exceeded {timeout_s} s") from None

    if proc.returncode != 0:
        if proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
            raise SandboxError("parse_timeout", "Parser exceeded its CPU-time limit")
        if b"MemoryError" in stderr[-4000:]:
            raise SandboxError("parse_memory", f"Parser exceeded the {memory_mb} MB memory limit")
        raise SandboxError("parse_crashed", f"Parser exited with code {proc.returncode}")
    if len(stdout) > MAX_STDOUT_BYTES:
        raise SandboxError("parse_output_too_large", "Parser output exceeded the size limit")
    try:
        payload = json.loads(stdout)
        if payload.get("ok"):
            return ParsedDocument.model_validate(payload["document"])
        return Rejected(code=str(payload["code"]), message=str(payload["message"]))
    except (ValueError, KeyError, ValidationError, AttributeError) as exc:
        raise SandboxError("parse_bad_output", "Parser returned malformed output") from exc
