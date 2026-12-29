"""Evidence-traceable query records used by investigation and rule engines."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import duckdb

from fraud_workbench.db import fetch_dicts


@dataclass
class EvidenceQuery:
    name: str
    sql: str
    parameters: dict[str, Any] = field(default_factory=dict)
    result: Any = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EvidenceLog:
    def __init__(self) -> None:
        self.queries: list[EvidenceQuery] = []

    def run(
        self,
        con: duckdb.DuckDBPyConnection,
        name: str,
        sql: str,
        parameters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        cleaned = " ".join(sql.split())
        rows = fetch_dicts(con, sql)
        stored: object = rows
        if len(rows) > 25:
            stored = {
                "row_count": len(rows),
                "truncated": True,
                "preview": rows[:25],
            }
        self.queries.append(
            EvidenceQuery(
                name=name,
                sql=cleaned,
                parameters=parameters or {},
                result=stored,
            )
        )
        return rows

    def to_list(self) -> list[dict[str, Any]]:
        return [q.to_dict() for q in self.queries]
