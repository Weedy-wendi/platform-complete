"""Run a real evaluation against a catalog dataset version.

The REST `/v1/runs` port is currently an in-memory adapter; this script executes
the real evaluation module and writes `run` / `run_item` / `score` rows so MCP
and the report API can read the result.

Examples:

    # deterministic demo (echoes the expected answer)
    python scripts/run_evaluation.py `
        --tenant-id <TENANT_ID> `
        --dataset-id <DATASET_ID> `
        --dataset-version 1 `
        --adapter echo

    # real HTTP target (target.json contains adapter=http_json)
    python scripts/run_evaluation.py `
        --tenant-id <TENANT_ID> `
        --dataset-id <DATASET_ID> `
        --dataset-version 1 `
        --target-config target.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.context import TenantContext
from app.core.db import create_engine_from_dsn, make_session_factory
from app.core.secrets import DEFAULT_SECRET_RESOLVER
from app.modules.catalog.public import CatalogService, DatasetVersionRef
from app.modules.evaluation.public import (
    AgentRequest,
    AgentResponse,
    EvaluationService,
    SampleInput,
    StartRunRequest,
    build_adapter,
)

_RULES = ("exact_match", "contains", "token_f1", "regex")


class EchoAdapter:
    """Deterministic demo adapter: returns the expected value."""

    def __init__(self, expected_field: str = "answer") -> None:
        self.expected_field = expected_field

    def invoke(self, ctx: TenantContext, request: AgentRequest) -> AgentResponse:
        output = request.expected
        if output is None:
            output = request.payload.get(self.expected_field, "")
        return AgentResponse(
            output=str(output),
            trace_id=f"echo-{request.sample_key}",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
            cost_usd=0.0,
        )


def _load_samples(
    catalog: CatalogService,
    ctx: TenantContext,
    dataset_id: str,
    version: int,
    *,
    limit: int | None,
    expected_field: str,
) -> tuple[DatasetVersionRef, list[SampleInput]]:
    ref = catalog.get_version(
        ctx, DatasetVersionRef(ctx.tenant_id, dataset_id, version, "")
    ).ref
    samples: list[SampleInput] = []
    cursor: str | None = None
    while True:
        page = catalog.page_samples(ctx, ref, cursor, 100)
        for sample in page.items:
            payload = dict(sample.payload or {})
            expected = payload.get(expected_field, payload.get("expected"))
            samples.append(
                SampleInput(
                    sample_key=sample.sample_key,
                    payload=payload,
                    expected=expected,
                    raw_ref=sample.artifact_id,
                )
            )
            if limit is not None and len(samples) >= limit:
                return ref, samples
        cursor = page.next_cursor
        if not cursor:
            break
    return ref, samples


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a real evaluation.")
    parser.add_argument("--dsn", default=os.environ.get("PINGCE_DATABASE_URL", ""))
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--dataset-version", type=int, required=True)
    parser.add_argument("--subject-id", default="evaluator")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--expected-field", default="answer")
    parser.add_argument("--metric", default="accuracy")
    parser.add_argument(
        "--direction",
        default="higher_is_better",
        choices=("higher_is_better", "lower_is_better"),
    )
    parser.add_argument("--rule", default="exact_match", choices=_RULES)
    parser.add_argument("--regex", default="", help="pattern when --rule regex")
    parser.add_argument("--adapter", default="echo", choices=("echo", "target"))
    parser.add_argument(
        "--target-config",
        default="",
        help="JSON file or inline JSON for http_json/openai_compat",
    )
    parser.add_argument("--target-adapter-version", default="1")
    parser.add_argument("--target-config-version", default="1")
    parser.add_argument("--client-request-id", default="")
    parser.add_argument("--budget-usd", type=float, default=None)
    args = parser.parse_args()
    if not args.dsn:
        parser.error("--dsn or PINGCE_DATABASE_URL is required")

    engine = create_engine_from_dsn(args.dsn)
    factory = make_session_factory(engine)
    catalog = CatalogService(factory)
    service = EvaluationService(factory)
    ctx = TenantContext(
        tenant_id=args.tenant_id,
        subject_id=args.subject_id,
        scopes=frozenset({"*"}),
        trace_id="run-evaluation",
    )

    ref, samples = _load_samples(
        catalog,
        ctx,
        args.dataset_id,
        args.dataset_version,
        limit=args.limit,
        expected_field=args.expected_field,
    )
    if not samples:
        raise SystemExit("dataset version has no samples")

    evaluator: dict[str, object] = {
        "id": f"ev-{args.rule}",
        "name": args.rule,
        "kind": "rule",
        "rule": args.rule,
        "metric": {"name": args.metric, "direction": args.direction},
    }
    if args.rule == "regex":
        if not args.regex:
            parser.error("--regex is required when --rule regex")
        evaluator["pattern"] = args.regex

    target_config: dict[str, object] = {
        "adapter": "echo" if args.adapter == "echo" else "http_json",
        "config_version": args.target_config_version,
        "adapter_version": args.target_adapter_version,
    }
    adapter = EchoAdapter(args.expected_field)
    if args.adapter == "target":
        if not args.target_config:
            parser.error("--target-config is required when --adapter target")
        raw = args.target_config
        if Path(raw).is_file():
            target_config = json.loads(Path(raw).read_text(encoding="utf-8"))
        else:
            target_config = json.loads(raw)
        target_config.setdefault("config_version", args.target_config_version)
        target_config.setdefault("adapter_version", args.target_adapter_version)
        adapter = build_adapter(target_config, secret_resolver=DEFAULT_SECRET_RESOLVER)

    request = StartRunRequest(
        client_request_id=args.client_request_id or f"eval-{int(time.time())}",
        dataset_id=args.dataset_id,
        dataset_version=args.dataset_version,
        dataset_hash=ref.content_hash,
        samples=tuple(samples),
        target_config=target_config,
        evaluator_versions=(evaluator,),
        metric_configs=({"name": args.metric, "direction": args.direction},),
        sampling={"strategy": "full", "seed": 0},
        code_version="dev",
        adapter_version=args.target_adapter_version,
        target_config_version=args.target_config_version,
        mode="record",
        env="local",
        budget_usd=args.budget_usd,
    )
    run = service.start_run(ctx, request)
    result = service.execute(ctx, run.run_id, adapter=adapter)
    metrics = (
        ", ".join(f"{metric.name}={metric.value:.4f}" for metric in result.metrics)
        or "none"
    )
    print(f"run_id={result.run_id}")
    print(f"status={result.status}")
    print(f"manifest_hash={result.manifest_hash}")
    print(
        f"items total={result.total_items} succeeded={result.succeeded_items} failed={result.failed_items}"
    )
    print(f"metrics={metrics}")
    print(f"report=http://127.0.0.1:8000/v1/reports/{result.run_id}?format=markdown")
    engine.dispose()
    return 0 if result.status in {"succeeded", "succeeded_with_errors"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
