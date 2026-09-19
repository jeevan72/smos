#!/usr/bin/env python3
"""Local, privacy-preserving recording and summaries for SimpleMode user studies."""

from __future__ import annotations

import argparse
import json
import re
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


TASKS = frozenset({"onboarding", "applications", "assistant", "terminal-safety", "settings"})
PROVIDERS = frozenset({"offline", "ollama", "none"})


@dataclass(frozen=True)
class EvaluationResult:
    participant_id: str
    task: str
    success: bool
    seconds: float
    confidence: int
    help_requests: int = 0
    offline: bool = True
    provider: str = "offline"
    notes: str = ""
    recorded_at: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", self.participant_id):
            raise ValueError("Participant ID must contain only letters, numbers, underscores, or hyphens.")
        if self.task not in TASKS:
            raise ValueError(f"Unsupported evaluation task: {self.task}")
        if self.seconds < 0:
            raise ValueError("Duration cannot be negative.")
        if not 1 <= self.confidence <= 5:
            raise ValueError("Confidence must be between 1 and 5.")
        if self.help_requests < 0:
            raise ValueError("Help requests cannot be negative.")
        if self.provider not in PROVIDERS:
            raise ValueError(f"Unsupported provider: {self.provider}")
        if len(self.notes) > 500:
            raise ValueError("Notes must be 500 characters or fewer.")

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["recorded_at"] = self.recorded_at or datetime.now(timezone.utc).isoformat()
        return data


def append_result(path: Path, result: EvaluationResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")


def load_results(path: Path) -> tuple[EvaluationResult, ...]:
    if not path.is_file():
        return ()
    results: list[EvaluationResult] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            results.append(EvaluationResult(
                participant_id=str(data["participant_id"]),
                task=str(data["task"]),
                success=bool(data["success"]),
                seconds=float(data["seconds"]),
                confidence=int(data["confidence"]),
                help_requests=int(data.get("help_requests", 0)),
                offline=bool(data.get("offline", True)),
                provider=str(data.get("provider", "offline")),
                notes=str(data.get("notes", "")),
                recorded_at=str(data.get("recorded_at", "")),
            ))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise ValueError(f"Invalid evaluation result on line {line_number}: {error}") from error
    return tuple(results)


def summarize(results: tuple[EvaluationResult, ...]) -> dict[str, float | int]:
    if not results:
        return {"sessions": 0, "completion_rate": 0.0, "median_seconds": 0.0, "mean_confidence": 0.0, "total_help_requests": 0}
    return {
        "sessions": len(results),
        "completion_rate": round(sum(result.success for result in results) / len(results), 3),
        "median_seconds": round(statistics.median(result.seconds for result in results), 2),
        "mean_confidence": round(statistics.mean(result.confidence for result in results), 2),
        "total_help_requests": sum(result.help_requests for result in results),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Record local SimpleMode evaluation results")
    parser.add_argument("--file", type=Path, default=Path("evaluation-results.jsonl"), help="Local JSONL results file")
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record", help="Record one completed task")
    record.add_argument("--participant", required=True)
    record.add_argument("--task", choices=sorted(TASKS), required=True)
    record.add_argument("--success", action="store_true")
    record.add_argument("--seconds", type=float, required=True)
    record.add_argument("--confidence", type=int, required=True)
    record.add_argument("--help-requests", type=int, default=0)
    record.add_argument("--provider", choices=sorted(PROVIDERS), default="offline")
    record.add_argument("--online", action="store_true", help="Mark this session as online")
    record.add_argument("--notes", default="")
    commands.add_parser("summary", help="Print aggregate results")
    args = parser.parse_args()
    if args.command == "record":
        append_result(args.file, EvaluationResult(
            participant_id=args.participant,
            task=args.task,
            success=args.success,
            seconds=args.seconds,
            confidence=args.confidence,
            help_requests=args.help_requests,
            offline=not args.online,
            provider=args.provider,
            notes=args.notes,
        ))
        print(f"Saved evaluation result to {args.file}")
        return 0
    print(json.dumps(summarize(load_results(args.file)), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
