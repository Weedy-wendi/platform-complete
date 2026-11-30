"""Seed a demo project, dataset and version for the running local stack.

The seed uses the catalog service directly, so it computes the content hash and
respects the immutable-version rules. It is safe to run repeatedly: an existing
project/dataset is reused and an identical sample set is deduplicated.

    $env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"
    python scripts/seed_demo.py --tenant-id <TENANT_ID>
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.context import TenantContext
from app.core.db import create_engine_from_dsn, make_session_factory
from app.modules.catalog.public import CatalogService, DatasetQuery, SchemaField


def _find_project(catalog: CatalogService, ctx: TenantContext, name: str) -> str | None:
    page = catalog.list_projects(ctx, None, 100)
    for project in page.items:
        if project.name == name:
            return project.id
    cursor = page.next_cursor
    while cursor:
        page = catalog.list_projects(ctx, cursor, 100)
        for project in page.items:
            if project.name == name:
                return project.id
        cursor = page.next_cursor
    return None


def _find_dataset(
    catalog: CatalogService, ctx: TenantContext, project_id: str, name: str
) -> str | None:
    page = catalog.search_datasets(
        ctx, DatasetQuery(query=name, project_id=project_id), None, 100
    )
    for dataset in page.items:
        if dataset.name == name:
            return dataset.id
    cursor = page.next_cursor
    while cursor:
        page = catalog.search_datasets(
            ctx, DatasetQuery(query=name, project_id=project_id), cursor, 100
        )
        for dataset in page.items:
            if dataset.name == name:
                return dataset.id
        cursor = page.next_cursor
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Create demo catalog data.")
    parser.add_argument("--dsn", default=os.environ.get("PINGCE_DATABASE_URL", ""))
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--subject-id", default="seed")
    parser.add_argument("--project-name", default="Demo Project")
    parser.add_argument("--dataset-name", default="Demo Dataset")
    args = parser.parse_args()
    if not args.dsn:
        parser.error("--dsn or PINGCE_DATABASE_URL is required")

    engine = create_engine_from_dsn(args.dsn)
    factory = make_session_factory(engine)
    catalog = CatalogService(factory)
    ctx = TenantContext(
        tenant_id=args.tenant_id,
        subject_id=args.subject_id,
        scopes=frozenset({"*"}),
        trace_id="seed-demo",
    )

    project_id = _find_project(catalog, ctx, args.project_name)
    if project_id is None:
        project = catalog.create_project(ctx, args.project_name, "Seeded demo project")
        project_id = project.id
        print(f"created_project={project_id}")
    else:
        print(f"existing_project={project_id}")

    dataset_id = _find_dataset(catalog, ctx, project_id, args.dataset_name)
    if dataset_id is None:
        dataset = catalog.create_dataset(
            ctx,
            project_id=project_id,
            name=args.dataset_name,
            description="Seeded demo dataset",
            tags=("demo", "smoke"),
        )
        dataset_id = dataset.id
        print(f"created_dataset={dataset_id}")
    else:
        print(f"existing_dataset={dataset_id}")

    fields = (
        SchemaField(name="question", type="string", nullable=False),
        SchemaField(name="answer", type="string", nullable=False),
    )
    samples = [
        {"sample_key": "demo-1", "payload": {"question": "1+1?", "answer": "2"}},
        {"sample_key": "demo-2", "payload": {"question": "2+2?", "answer": "4"}},
        {
            "sample_key": "demo-3",
            "payload": {"question": "Capital of France?", "answer": "Paris"},
        },
    ]
    ref = catalog.publish_version(ctx, dataset_id, samples, schema_fields=fields)
    print(
        f"dataset_id={dataset_id} version={ref.version} content_hash={ref.content_hash}"
    )
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
