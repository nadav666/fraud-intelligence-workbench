"""Semantic fraud schema mapping, clarifying questions, and YAML I/O."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from fraud_workbench.profile import DatasetProfile, JoinCandidate, TableProfile

CANONICAL_FIELDS = (
    "timestamp",
    "amount",
    "transaction_id",
    "entity",
    "account",
    "card",
    "counterparty",
    "merchant",
    "label",
    "fraud_flag",
    "score",
    "status",
    "decision",
    "fraud_reported_at",
    "chargeback_at",
)

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": (
        "timestamp",
        "ts",
        "datetime",
        "event_time",
        "event_ts",
        "txn_time",
        "txn_ts",
        "transaction_time",
        "transaction_dt",
        "booked_at",
        "created_at",
        "occurred_at",
        "time",
        "date",
        "step",
    ),
    "amount": (
        "amount",
        "amount_usd",
        "amt",
        "gross_amt",
        "gross_amount",
        "transaction_amt",
        "transaction_amount",
        "payment_amount",
        "value",
        "txn_amount",
    ),
    "transaction_id": (
        "transaction_id",
        "trx_id",
        "txn_id",
        "tx_id",
        "payment_id",
        "pmt_ref",
        "pmt_id",
        "id",
        "trans_id",
    ),
    "entity": (
        "entity",
        "entity_id",
        "customer_id",
        "user_id",
        "account",
        "account_id",
        "acct",
        "acct_no",
        "payer_acct",
        "nameorig",
        "pan",
        "card",
        "card_id",
        "card1",
    ),
    "account": (
        "account",
        "account_id",
        "acct",
        "acct_no",
        "payer_acct",
        "customer_id",
        "nameorig",
    ),
    "card": ("card", "card_id", "pan", "card_number", "card1", "bin"),
    "counterparty": (
        "counterparty",
        "counterparty_id",
        "payee",
        "payee_iban",
        "merchant",
        "merchant_id",
        "namedest",
        "beneficiary",
    ),
    "merchant": ("merchant", "merchant_id", "merchant_name", "merch"),
    "label": (
        "label",
        "fraud_flag",
        "fraud",
        "is_fraud",
        "isfraud",
        "fraud_reported",
        "fraud_case",
        "chargeback",
        "isflaggedfraud",
    ),
    "fraud_flag": (
        "fraud_flag",
        "fraud_reported",
        "is_fraud",
        "isfraud",
        "fraud_case",
        "fraud",
        "chargeback",
    ),
    "score": ("score", "risk_score", "fraud_score", "model_score", "risk_band"),
    "status": ("status", "decision", "outcome", "result", "auth_result", "state"),
    "decision": ("decision", "outcome", "status", "challenge_result", "auth_decision"),
    "fraud_reported_at": (
        "fraud_reported_at",
        "reported_at",
        "fraud_report_date",
        "label_reported_at",
    ),
    "chargeback_at": ("chargeback_at", "chargeback_date", "chargeback_reported_at"),
}


class FieldMapping(BaseModel):
    table: str
    column: str
    confidence: float = 0.0
    reason: str = ""


class JoinMapping(BaseModel):
    left_table: str
    left_key: str
    right_table: str
    right_key: str
    how: Literal["left", "inner"] = "left"
    cardinality: str = "unknown"
    preserve_grain: bool = True
    notes: str = ""


class ClarifyingQuestion(BaseModel):
    id: str
    prompt: str
    options: list[str] = Field(default_factory=list)
    related_fields: list[str] = Field(default_factory=list)
    status: Literal["open", "answered"] = "open"
    answer: str | None = None


class LabelMaturityConfig(BaseModel):
    """Human assumption about how late fraud labels may arrive.

    Missing from older schema maps. Those maps stay valid and are treated as unknown.
    """

    status: Literal["unknown", "window", "complete"] = "unknown"
    window_days: int | None = None
    confirmed: bool = False
    notes: str = ""


class SchemaMap(BaseModel):
    version: int = 1
    dataset_name: str
    base_table: str
    approved: bool = False
    fields: dict[str, FieldMapping | None] = Field(default_factory=dict)
    joins: list[JoinMapping] = Field(default_factory=list)
    questions: list[ClarifyingQuestion] = Field(default_factory=list)
    view_name: str = "fraud_events"
    notes: str = ""
    label_maturity: LabelMaturityConfig = Field(default_factory=LabelMaturityConfig)

    def mapped_column(self, field: str) -> FieldMapping | None:
        value = self.fields.get(field)
        return value


def _norm(name: str) -> str:
    return name.lower().replace("-", "_")


def _score_column(column: str, aliases: tuple[str, ...]) -> float:
    n = _norm(column)
    if n in aliases:
        # Earlier aliases are stronger.
        idx = aliases.index(n)
        return 1.0 - (idx * 0.02)
    for i, alias in enumerate(aliases):
        if alias in n or n in alias:
            return 0.72 - (i * 0.01)
    return 0.0


def detect_base_table(profile: DatasetProfile) -> str:
    """Pick the fact table: timestamp + amount + identifier, then largest row count."""
    best_name = profile.tables[0].name
    best_score = -1.0
    for table in profile.tables:
        cols = [_norm(c.name) for c in table.columns]
        score = 0.0
        if any(_score_column(c, FIELD_ALIASES["timestamp"]) >= 0.7 for c in cols):
            score += 3
        if any(_score_column(c, FIELD_ALIASES["amount"]) >= 0.7 for c in cols):
            score += 3
        if any(_score_column(c, FIELD_ALIASES["transaction_id"]) >= 0.7 for c in cols):
            score += 2
        score += min(table.row_count, 1_000_000) / 1_000_000
        if score > best_score:
            best_score = score
            best_name = table.name
    return best_name


def _best_field(
    tables: list[TableProfile],
    field: str,
    preferred_table: str | None = None,
) -> tuple[FieldMapping | None, list[tuple[str, str, float]]]:
    aliases = FIELD_ALIASES[field]
    ranked: list[tuple[str, str, float]] = []
    for table in tables:
        for col in table.columns:
            score = _score_column(col.name, aliases)
            if preferred_table and table.name == preferred_table:
                score += 0.05
            if score >= 0.65:
                ranked.append((table.name, col.name, min(score, 1.0)))
    ranked.sort(key=lambda x: x[2], reverse=True)
    if not ranked:
        return None, []
    table, column, score = ranked[0]
    mapping = FieldMapping(
        table=table,
        column=column,
        confidence=round(score, 3),
        reason=f"Matched alias list for canonical field '{field}'",
    )
    return mapping, ranked


def _join_from_candidate(candidate: JoinCandidate, base_table: str) -> JoinMapping:
    # Orient the join so the base/fact table is on the left when possible.
    if candidate.right_table == base_table and candidate.left_table != base_table:
        left_table, left_key = candidate.right_table, candidate.right_column
        right_table, right_key = candidate.left_table, candidate.left_column
        left_unique, right_unique = candidate.right_unique, candidate.left_unique
    else:
        left_table, left_key = candidate.left_table, candidate.left_column
        right_table, right_key = candidate.right_table, candidate.right_column
        left_unique, right_unique = candidate.left_unique, candidate.right_unique

    if left_unique and right_unique:
        cardinality = "one_to_one"
    elif (not left_unique) and right_unique:
        cardinality = "many_to_one"
    elif left_unique and (not right_unique):
        cardinality = "one_to_many"
    else:
        cardinality = "many_to_many"

    preserve = cardinality != "one_to_many" and cardinality != "many_to_many"
    # one_to_many from fact to dimension still needs grain preservation.
    if cardinality in {"one_to_many", "many_to_many"}:
        preserve = True
    if candidate.right_table == base_table and candidate.left_table != base_table:
        left_overlap, right_overlap = candidate.overlap_rate_right, candidate.overlap_rate_left
    else:
        left_overlap, right_overlap = candidate.overlap_rate_left, candidate.overlap_rate_right
    notes = (
        f"overlap={candidate.overlap_distinct}; "
        f"left_overlap={left_overlap:.2%}; "
        f"right_overlap={right_overlap:.2%}"
    )
    return JoinMapping(
        left_table=left_table,
        left_key=left_key,
        right_table=right_table,
        right_key=right_key,
        how="left",
        cardinality=cardinality,
        preserve_grain=True if preserve else True,
        notes=notes,
    )


def propose_joins(profile: DatasetProfile, base_table: str) -> list[JoinMapping]:
    chosen: list[JoinMapping] = []
    used_right: set[str] = set()
    for candidate in profile.join_candidates:
        tables = {candidate.left_table, candidate.right_table}
        if base_table not in tables and not any(
            base_table in {j.left_table, j.right_table} for j in chosen
        ):
            # Allow a second-hop join later.
            pass
        mapping = _join_from_candidate(candidate, base_table)
        if mapping.right_table in used_right or mapping.right_table == mapping.left_table:
            continue
        # Keep high-scoring, high-overlap keys.
        if candidate.score < 0.55:
            continue
        if max(candidate.overlap_rate_left, candidate.overlap_rate_right) < 0.4:
            continue
        chosen.append(mapping)
        used_right.add(mapping.right_table)
        if len(chosen) >= 6:
            break

    # Second hop: connect remaining tables to already joined tables.
    joined = {base_table} | {j.right_table for j in chosen} | {j.left_table for j in chosen}
    for candidate in profile.join_candidates:
        mapping = _join_from_candidate(candidate, base_table)
        if mapping.right_table in used_right:
            continue
        if mapping.left_table in joined and mapping.right_table not in joined:
            if candidate.score < 0.55:
                continue
            chosen.append(mapping)
            used_right.add(mapping.right_table)
            joined.add(mapping.right_table)
    return chosen


def build_questions(schema: SchemaMap, profile: DatasetProfile) -> list[ClarifyingQuestion]:
    questions: list[ClarifyingQuestion] = []

    def add(qid: str, prompt: str, options: list[str], fields: list[str]) -> None:
        if len(questions) >= 5:
            return
        questions.append(
            ClarifyingQuestion(
                id=qid, prompt=prompt, options=options, related_fields=fields
            )
        )

    label = schema.fields.get("label")
    fraud_flag = schema.fields.get("fraud_flag")
    # Competing fraud labels.
    label_candidates: list[str] = []
    for table in profile.tables:
        for col in table.columns:
            name = _norm(col.name)
            if name.endswith("_at") or name.endswith("_date") or name.endswith("_ts"):
                continue
            if _score_column(col.name, FIELD_ALIASES["label"]) >= 0.7:
                label_candidates.append(f"{table.name}.{col.name}")
    unique_labels = list(dict.fromkeys(label_candidates))
    if len(unique_labels) > 1:
        add(
            "q_label",
            "Several columns look like a fraud label. Which one should be the canonical fraud_flag for investigations?",
            unique_labels,
            ["label", "fraud_flag"],
        )

    entity_candidates: list[str] = []
    for table in profile.tables:
        for col in table.columns:
            if _score_column(col.name, FIELD_ALIASES["entity"]) >= 0.7:
                entity_candidates.append(f"{table.name}.{col.name}")
    unique_entities = list(dict.fromkeys(entity_candidates))
    if len(unique_entities) > 1:
        add(
            "q_entity",
            "Which column is the primary entity for velocity and network analysis (account, card, or customer)?",
            unique_entities[:6],
            ["entity", "account", "card"],
        )

    ts = schema.fields.get("timestamp")
    if ts is None:
        add(
            "q_timestamp_missing",
            "No timestamp column was confidently mapped. Which column is the event time?",
            [f"{t.name}.{c.name}" for t in profile.tables for c in t.columns][:8],
            ["timestamp"],
        )
    elif ts.column.lower() in {"step", "transactiondt", "transaction_dt"}:
        add(
            "q_timestamp_unit",
            f"Column {ts.table}.{ts.column} looks like a relative step or timedelta, not a wall-clock timestamp. How should periods be interpreted?",
            ["treat as sequential step", "convert using a documented origin timestamp", "use a different column"],
            ["timestamp"],
        )

    amount = schema.fields.get("amount")
    if amount is None:
        add(
            "q_amount_missing",
            "No amount column was confidently mapped. Which column is the transaction amount?",
            [f"{t.name}.{c.name}" for t in profile.tables for c in t.columns][:8],
            ["amount"],
        )

    if schema.joins:
        ambiguous = [
            j
            for j in schema.joins
            if j.cardinality in {"one_to_many", "many_to_many", "unknown"}
        ]
        if ambiguous:
            j = ambiguous[0]
            add(
                "q_join_cardinality",
                (
                    f"Join {j.left_table}.{j.left_key} → {j.right_table}.{j.right_key} "
                    f"looks {j.cardinality}. Should the analytical view preserve one row per "
                    f"{schema.base_table} record (aggregate the many side)?"
                ),
                [
                    "yes, preserve grain and aggregate the many side",
                    "no, allow fan-out for this investigation view",
                ],
                ["joins"],
            )
        else:
            j = schema.joins[0]
            add(
                "q_join_confirm",
                (
                    f"Confirm the proposed join {j.left_table}.{j.left_key} = "
                    f"{j.right_table}.{j.right_key} ({j.cardinality})."
                ),
                ["confirm", "edit join keys", "drop this join"],
                ["joins"],
            )
    elif len(profile.tables) > 1:
        add(
            "q_joins_missing",
            "Multiple tables were loaded but no high-confidence join was proposed. Which keys should relate the tables?",
            [
                f"{c.left_table}.{c.left_column}={c.right_table}.{c.right_column}"
                for c in profile.join_candidates[:5]
            ]
            or ["no join — analyse tables separately"],
            ["joins"],
        )

    status = schema.fields.get("status") or schema.fields.get("decision")
    if status is not None:
        add(
            "q_status",
            f"Confirm {status.table}.{status.column} is the decision / status field used for approval vs decline analysis.",
            ["confirm", "use a different column", "no decision field"],
            ["status", "decision"],
        )

    # Always return 3–5 questions.
    fillers = [
        (
            "q_currency",
            "Is the mapped amount already in a single analysis currency, or do we need an FX conversion field?",
            ["single currency", "needs FX conversion", "amount is not monetary"],
            ["amount"],
        ),
        (
            "q_timezone",
            "Are event timestamps stored in UTC, a local processing timezone, or mixed offsets?",
            ["UTC", "local timezone", "mixed / unknown"],
            ["timestamp"],
        ),
        (
            "q_grain",
            f"Is one row in {schema.base_table} equal to one payment / authorization attempt?",
            ["yes", "no — rows are legs or retries", "unsure"],
            ["transaction_id"],
        ),
    ]
    for qid, prompt, options, fields in fillers:
        if len(questions) >= 3:
            break
        add(qid, prompt, options, fields)
    while len(questions) < 3:
        add(
            f"q_confirm_{len(questions)+1}",
            "Please confirm the proposed canonical mapping before the unified view is created.",
            ["approve mapping", "edit mapping"],
            ["fields"],
        )
    questions.append(
        ClarifyingQuestion(
            id="q_label_maturity",
            prompt=(
                "Fraud labels can arrive after the event. How many days after an event "
                "should labels be treated as possibly incomplete? Answer with a number of days, "
                "'complete' if labels are final through the extract date, or 'unknown'."
            ),
            options=["unknown", "complete", "7", "14", "30", "other"],
            related_fields=["label", "fraud_flag"],
        )
    )
    return questions


def propose_schema_map(
    profile: DatasetProfile, dataset_name: str
) -> SchemaMap:
    if not profile.tables:
        raise ValueError("Cannot propose a schema map for an empty dataset")
    base = detect_base_table(profile)
    fields: dict[str, FieldMapping | None] = {}
    for field in CANONICAL_FIELDS:
        mapping, _ranked = _best_field(profile.tables, field, preferred_table=base)
        fields[field] = mapping

    # Keep entity aligned with account/card when those are stronger domain fits.
    if fields.get("card") and fields["card"] and fields["card"].column.lower() in {
        "pan",
        "card",
        "card_id",
        "card1",
    }:
        if fields.get("entity") is None or (
            fields["entity"] and fields["entity"].column.lower() in {"bin", "issuer"}
        ):
            fields["entity"] = fields["card"]
    if fields.get("account") and (fields.get("entity") is None):
        fields["entity"] = fields["account"]

    joins = propose_joins(profile, base) if len(profile.tables) > 1 else []
    schema = SchemaMap(
        dataset_name=dataset_name,
        base_table=base,
        approved=False,
        fields=fields,
        joins=joins,
        view_name="fraud_events",
        notes="Proposed automatically. Review clarifying questions before approval.",
    )
    schema.questions = build_questions(schema, profile)
    schema.label_maturity = LabelMaturityConfig(
        status="unknown",
        confirmed=False,
        notes="Confirm the maturity window during onboarding. Unknown is an acceptable answer.",
    )
    return schema


def dump_schema_map(schema: SchemaMap, path: str | Path) -> Path:
    from fraud_workbench.paths import resolve_user_path

    out = resolve_user_path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = schema.model_dump(mode="json")
    out.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out


def load_schema_map(path: str | Path) -> SchemaMap:
    from fraud_workbench.paths import resolve_user_path

    resolved = resolve_user_path(path)
    raw = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"schema_map.yaml must be a mapping: {path}")
    return SchemaMap.model_validate(raw)


def schema_map_to_dict(schema: SchemaMap) -> dict[str, Any]:
    return schema.model_dump(mode="json")
