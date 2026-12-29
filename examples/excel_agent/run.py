"""CLI for English free-form Excel tasks and published scripted/live cases.

All actual Excel work remains inside the Domain; this module composes the
existing TriCall APIs and never grants extra capabilities to a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

from tricall_harness import ChatMessage, PhaseExecutionError
from tricall_harness.adapters import OpenAICompatibleChatModel

from .app import run_agent
from .cases import CASES
from .errors import DomainError
from .fixtures import SAMPLE_IDS, initialize_demo
from .permissions import FilePermissions
from .scripted import ScriptedModel
from .workbooks import WorkbookSession


MAX_TASK_CHARS = 8000
MAX_HISTORY_MESSAGES = 8


def result_details(result) -> dict:
    return {
        "stop_reason": result.stop_reason, "sufficient": result.sufficient,
        "steps": [{"step_id": x.step_id, "kind": x.kind, "name": x.name,
                   "arguments": x.arguments, "status": x.status, "attempts": x.attempts,
                   "duration_ms": x.duration_ms, "output": x.output, "error_type": x.error_type}
                  for x in result.steps],
        "evaluations": [{"sufficient": x.sufficient, "reason": x.reason,
                         "additional_steps": [{"kind": p.kind, "name": p.name, "arguments": p.arguments}
                                              for p in x.additional_steps]}
                        for x in result.evaluations],
        "phase_events": [x.details for x in result.trace if x.event == "phase_completed"],
        "rejected_steps": [x.details for x in result.trace if x.event == "step_rejected"],
        "model_tokens_reported": result.usage.total_tokens if result.usage.reported else None,
        "duration_ms": round(result.duration_ms, 2),
    }


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(
        description="Excel Agent v0.2: host-authorized, natural-language Excel operations with TriCall Harness."
    )
    value.add_argument("--workspace", default="excel_workspace",
                       help="Authorized local workspace (default: ./excel_workspace).")
    value.add_argument("--init-demo", action="store_true",
                       help="Copy bundled synthetic workbooks into workspace/input; never overwrite.")
    value.add_argument("--list-cases", action="store_true", help="List the English example questions and exit.")
    value.add_argument("--mode", choices=("scripted", "live"), default=None,
                       help="Provider mode: defaults to scripted for cases, live for --question/--interactive.")
    query = value.add_mutually_exclusive_group()
    query.add_argument("--case", choices=tuple(CASES), help="Run a published English case.")
    query.add_argument("--question", help="Run one custom natural-language task with a live model.")
    query.add_argument("--interactive", action="store_true",
                       help="Start a multi-turn live session with the same authorized workbooks.")
    value.add_argument("--files", nargs="+",
                       help="Host-selected paths relative to workspace; live mode only.")
    value.add_argument("--allow-write", action="store_true",
                       help="Explicitly authorize Domain writes AND Core side effects for this session.")
    value.add_argument("--details", action="store_true",
                       help="Print execution evidence; may contain workbook content.")
    value.add_argument("--timeout", type=float, default=60,
                       help="Per-model-call HTTP timeout in seconds (default: 60).")
    return value


def _validate_task(question: str) -> None:
    if not question.strip():
        raise DomainError("EMPTY_QUESTION", "Provide a nonempty task.")
    if len(question) > MAX_TASK_CHARS:
        raise DomainError("QUESTION_TOO_LONG", f"Task exceeds the {MAX_TASK_CHARS}-character limit.")


def _print_receipts(session: WorkbookSession, first: int = 0) -> None:
    print("\nSaved outputs (actual Domain receipts):")
    new = session.saved_receipts[first:]
    if not new:
        print("  None")
    for receipt in new:
        print(" ", (session.permissions.root / receipt["output_file"]).resolve())
        print("   Original unchanged:", receipt["original_unchanged"], "| Reopened:",
              receipt["reopened_after_save"])
        if receipt["recalculation_required"]:
            print("   Formula text saved; Excel recalculation is still required.")


def _print_result(result, session: WorkbookSession, *, details: bool, first_receipt: int = 0) -> None:
    print("\nAnswer:\n" + result.answer)
    print("\nSufficient:", result.sufficient)
    print("Stop reason:", result.stop_reason)
    _print_receipts(session, first_receipt)
    if details:
        print(result.report())
        print("\nRun details:")
        print(json.dumps(result_details(result), ensure_ascii=False, indent=2))


def _print_phase_error(exc: PhaseExecutionError, session: WorkbookSession | None, first_receipt: int = 0) -> None:
    print(f"Model phase failed: {exc.phase}; cause type: {type(exc.__cause__).__name__}.")
    http_status = re.fullmatch(r"Model endpoint returned HTTP [0-9]{3}", str(exc.__cause__))
    if http_status:
        print(http_status.group(0))
    print("Check provider credentials, balance, JSON-object support, and network access. No automatic retry was performed.")
    if session and len(session.saved_receipts) > first_receipt:
        print("Files were already saved before this failure; inspect these before rerunning:")
        for receipt in session.saved_receipts[first_receipt:]:
            print(" ", session.permissions.root / receipt["output_file"])


def _print_session_status(session: WorkbookSession) -> None:
    print("Authorized workbooks (latest revision in this session):")
    for item in session.manifest():
        print(f"  {item['workbook']} | source: {item['filename']} | revision: {item['revision']}")
    print("Write authorized:", session.permissions.allow_write)
    if session.saved_receipts:
        print("Saved revisions:")
        for receipt in session.saved_receipts:
            print(" ", receipt["output_file"])
    else:
        print("No new workbooks have been saved in this session.")


def run_interactive(session: WorkbookSession, model, *, details: bool = False) -> int:
    """One authorized session, multiple real-LLM turns and revisions.

    User/assistant history is passed through TriCall's existing public contract.
    Each turn creates a fresh Harness but shares the trusted WorkbookSession.
    Failed model calls do not pretend previous file writes were rolled back.
    """
    history: list[ChatMessage] = []
    print("\nInteractive Excel Agent — English task examples; type :help for commands.")
    print("Write authorization applies to the entire session:", session.permissions.allow_write)
    while True:
        try:
            question = input("\nExcel task> ")
        except (EOFError, KeyboardInterrupt):
            print("\nSession closed. Saved workbook revisions remain on disk.")
            return 0
        command = question.strip().lower()
        if not command:
            continue
        if command in (":quit", ":exit", "quit", "exit"):
            print("Session closed. Saved workbook revisions remain on disk.")
            return 0
        if command == ":help":
            print("Enter an English Excel task, or use :status, :help, or :quit.")
            print("The model can only use the host-selected workbooks and registered Excel capabilities.")
            print("Writes create new revisions; originals and earlier revisions are not overwritten.")
            continue
        if command == ":status":
            _print_session_status(session)
            continue
        try:
            _validate_task(question)
            first_receipt = len(session.saved_receipts)
            result = run_agent(question, model, session, history=tuple(history))
            _print_result(result, session, details=details, first_receipt=first_receipt)
            # Keep exactly the user question and evidence-grounded answer as history.
            # TriCall's ContextLimits bound what the LLM sees on future turns.
            history.extend([ChatMessage("user", question), ChatMessage("assistant", result.answer)])
            if len(history) > MAX_HISTORY_MESSAGES:
                del history[:-MAX_HISTORY_MESSAGES]
        except DomainError as exc:
            print(f"Domain error [{exc.code}]: {exc}")
        except PhaseExecutionError as exc:
            _print_phase_error(exc, session, first_receipt)
        except (OSError, ValueError) as exc:
            print(f"Setup or file error ({type(exc).__name__}). Inspect the saved revisions before retrying.")


def main(argv: list[str] | None = None) -> int:
    options = parser().parse_args(argv)
    if options.list_cases:
        for name, case in CASES.items():
            print(f"{name} [{'WRITE' if case.writes else 'READ'}]: {case.question}")
        return 0
    session = None
    first_receipt = 0
    try:
        if options.init_demo:
            created = initialize_demo(options.workspace)
            print("Synthetic inputs ready:")
            for path in created:
                print(" ", path)
            if options.case is None and options.question is None and not options.interactive:
                return 0
        mode = options.mode or ("live" if options.question is not None or options.interactive else "scripted")
        if mode == "scripted" and (options.question is not None or options.interactive or options.files is not None):
            raise DomainError("SCRIPTED_DEMO_ONLY", "Scripted mode only supports published cases. Use live mode for your own files or task.")
        case = None if options.question is not None or options.interactive else CASES[options.case or "inspect"]
        question = None if options.interactive else (options.question if options.question is not None else case.question)
        if question is not None:
            _validate_task(question)
        files = options.files or [f"input/{name}.xlsx" for name in SAMPLE_IDS]
        permissions = FilePermissions(options.workspace, files, allow_write=options.allow_write)
        session = WorkbookSession(permissions)
        if mode == "scripted":
            for name in SAMPLE_IDS:
                expected = hashlib.sha256((Path(__file__).with_name("sample_data") / f"{name}.xlsx").read_bytes()).hexdigest()
                if session.original_hashes.get(name) != expected:
                    raise DomainError("SCRIPTED_FIXTURE_MISMATCH", "Scripted mode requires unchanged bundled fixtures. Use live mode for other data.")
            model = ScriptedModel(case, write_authorized=options.allow_write)
        else:
            settings = {name: os.getenv(name, "").strip()
                        for name in ("TRICALL_API_KEY", "TRICALL_BASE_URL", "TRICALL_MODEL")}
            if not all(settings.values()):
                raise DomainError("MISSING_MODEL_CONFIGURATION", "Set TRICALL_API_KEY, TRICALL_BASE_URL and TRICALL_MODEL in this shell. Never paste the key into source code.")
            model = OpenAICompatibleChatModel(base_url=settings["TRICALL_BASE_URL"], api_key=settings["TRICALL_API_KEY"],
                                             model=settings["TRICALL_MODEL"], timeout_seconds=options.timeout)
        print("=== TriCall Excel Agent v0.2 ===")
        print("Mode:", mode, "(no LLM reasoning)" if mode == "scripted" else "(real model; workbook evidence is sent to your provider)")
        print("Workspace:", permissions.root)
        print("Write authorized:", options.allow_write)
        print("Selected workbooks:", ", ".join(permissions.inputs))
        if options.interactive:
            return run_interactive(session, model, details=options.details)
        print("Question:", question)
        result = run_agent(question, model, session)
        _print_result(result, session, details=options.details, first_receipt=first_receipt)
        if mode == "scripted":
            print("\nNOTE: Scripted responses validate the integration. Token usage is unavailable.")
            if case.sufficient and (not case.writes or options.allow_write):
                execution_ok = bool(result.steps) and all(
                    s.status == "completed" and isinstance(s.output, dict) and s.output.get("ok") is True
                    for s in result.steps
                )
                if not execution_ok:
                    print("SCRIPTED FIXTURE CHECK FAILED: fixed model replies do not override the actual failed operation receipts.")
                    return 1
        return 0 if result.sufficient else 2
    except DomainError as exc:
        print(f"Domain error [{exc.code}]: {exc}")
        return 2
    except PhaseExecutionError as exc:
        _print_phase_error(exc, session, first_receipt)
        return 3
    except (OSError, ValueError) as exc:
        print(f"Setup or file error ({type(exc).__name__}). Check the workspace, selected files, and model endpoint configuration.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
