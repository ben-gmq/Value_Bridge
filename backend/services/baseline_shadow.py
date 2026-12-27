from sqlalchemy import (CHAR, BigInteger, Column, ForeignKey, ForeignKeyConstraint, Identity, Index, MetaData,
                        String, Table, UniqueConstraint)

AUDIT_COLUMNS = frozenset({"created_at", "updated_at", "created_by", "updated_by", "is_active",
                           "deleted_at", "deleted_by", "row_version"})
SNAPSHOT_COLUMNS = ("baseline_id", "source_id", "content_hash")
SHADOW_EXCLUDED: dict[str, tuple[str, ...]] = {}
CODE_LEN, LABEL_LEN = 40, 200


def code_pairs(live: Table) -> list[str]:
    out = []
    for c in live.columns:
        if c.name.endswith("_code_id"):
            p = c.name[: -len("_code_id")]
            cat = live.columns.get(f"{p}_category")
            if cat is not None and cat.computed is not None:
                out.append(p)
    return out


def snapshot_column_names(live: Table) -> list[str]:
    pk = {c.name for c in live.primary_key.columns}
    skip = set(SHADOW_EXCLUDED.get(live.name, ()))
    return [c.name for c in live.columns
            if c.name not in AUDIT_COLUMNS and c.name not in pk and c.computed is None and c.name not in skip]


def _expected(live: Table) -> list[tuple[str, object]]:
    cols = [(n, live.columns[n].type) for n in snapshot_column_names(live)]
    for p in code_pairs(live):
        cols += [(f"{p}_code", String(CODE_LEN)), (f"{p}_label", String(LABEL_LEN))]
    names = [n for n, _ in cols]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise ValueError(f"baseline_{live.name}: generated columns collide with copied ones: {sorted(dup)}")
    return cols


def shadow_table(live: Table, metadata: MetaData, *, baseline_fk: bool = True,
                 source_fk: bool = True) -> Table:
    name = f"baseline_{live.name}"
    (pk,) = live.primary_key.columns
    cols = [Column(f"{name}_id", BigInteger, Identity(), primary_key=True),
            Column("baseline_id", BigInteger,
                   ForeignKey("baseline.baseline_id", name=f"fk_{name}_baseline") if baseline_fk else None,
                   nullable=False),
            Column("source_id", BigInteger, nullable=False)]
    cols += [Column(n, t.copy() if hasattr(t, "copy") else t, nullable=True) for n, t in _expected(live)]
    cols.append(Column("content_hash", CHAR(64), nullable=False))
    extra = [UniqueConstraint("baseline_id", "source_id", name=f"uq_{name}_source"),
             Index(f"ix_{name}_source", "source_id")]
    if source_fk:
        extra.append(ForeignKeyConstraint(["source_id"], [f"{live.name}.{pk.name}"], name=f"fk_{name}_source",
                                          ondelete="NO ACTION"))
    return Table(name, metadata, *cols, *extra)


def _type_key(t) -> str:
    from sqlalchemy.dialects import postgresql
    return t.compile(dialect=postgresql.dialect()).upper().replace("CHARACTER VARYING", "VARCHAR")


def parity_problems(live: Table, shadow: Table) -> list[str]:
    expected = {n: _type_key(t) for n, t in _expected(live)}
    expected |= {"baseline_id": "BIGINT", "source_id": "BIGINT", "content_hash": "CHAR(64)",
                 f"baseline_{live.name}_id": "BIGINT"}
    actual = {c.name: _type_key(c.type) for c in shadow.columns}
    out = []
    if set(expected) - set(actual):
        out.append(f"{shadow.name}: missing {sorted(set(expected) - set(actual))}")
    if set(actual) - set(expected):
        out.append(f"{shadow.name}: unexpected {sorted(set(actual) - set(expected))}")
    out += [f"{shadow.name}.{n}: type {actual[n]} != live {expected[n]}"
            for n in sorted(set(expected) & set(actual)) if actual[n] != expected[n]]
    return out
