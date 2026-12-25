"""What happens after a process (CS-1…CS-4; history §1 Open): always the same, or it depends on a condition — a question
("Credit OK?") and one case per answer, each leading to another process of the same chart or ending there.

The one stored order between processes: everything else is still derived from data (D-38). "Always" is stored as nothing.
A decision is saved as a whole, under its process's row_version, so a question never lives with fewer than two cases and
a case never without its question. Cases retire and restore with the process that decides (step_retire.OWNED_BY_STEP); a
case that leads TO a process blocks that process's retire, by name."""
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased
from sqlalchemy.orm.attributes import flag_modified

from models import BfcNode, BfcNodeCase
from services import audit, lifecycle

MIN_CASES, MAX_CASES = 2, 20
# CS-3 (proposed): False → every case must name a next process.
ENDS_HERE_ALLOWED = True


def ref(n: BfcNode) -> dict:
    return {"bfc_node_id": n.bfc_node_id, "hier_code": n.hier_code, "node_name": n.node_name,
            "bfc_set_code": n.bfc_set_code}


def cases_from(db: Session, node_ids) -> list[BfcNodeCase]:
    return list(db.scalars(select(BfcNodeCase).where(BfcNodeCase.bfc_node_id.in_(node_ids), BfcNodeCase.is_active)
                           .order_by(BfcNodeCase.bfc_node_id, BfcNodeCase.seq_no, BfcNodeCase.bfc_node_case_id)))


def arrivals(db: Session, node_ids) -> list[dict]:
    """The cases that lead to these processes, each with the process that decides and its question."""
    src = aliased(BfcNode)
    rows = db.execute(select(BfcNodeCase, src).join(src, src.bfc_node_id == BfcNodeCase.bfc_node_id)
                      .where(BfcNodeCase.next_bfc_node_id.in_(node_ids), BfcNodeCase.is_active)
                      .order_by(src.hier_code, BfcNodeCase.seq_no)).all()
    return [{"bfc_node_case_id": c.bfc_node_case_id, "to_bfc_node_id": c.next_bfc_node_id, "from_node": ref(n),
             "question": n.decision_question, "case_label": c.case_label} for c, n in rows]


def shown(db: Session, nodes: list[BfcNode]) -> list[dict]:
    """The decision of each of these processes that has one, in the order given."""
    asking = [n for n in nodes if n.decision_question]
    if not asking:
        return []
    cases = cases_from(db, [n.bfc_node_id for n in asking])
    nexts = {n.bfc_node_id: n for n in db.scalars(select(BfcNode).where(
        BfcNode.bfc_node_id.in_({c.next_bfc_node_id for c in cases if c.next_bfc_node_id})))}
    return [{"bfc_node_id": n.bfc_node_id, "question": n.decision_question,
             "cases": [{"bfc_node_case_id": c.bfc_node_case_id, "case_label": c.case_label,
                        "next_node": ref(nexts[c.next_bfc_node_id]) if c.next_bfc_node_id else None}
                       for c in cases if c.bfc_node_id == n.bfc_node_id]} for n in asking]


def read(db: Session, node: BfcNode) -> dict:
    own = shown(db, [node])
    return {"bfc_node_id": node.bfc_node_id, "row_version": node.row_version,
            "question": own[0]["question"] if own else None, "cases": own[0]["cases"] if own else [],
            "comes_from": arrivals(db, [node.bfc_node_id])}


def _key(label: str) -> str:
    return label.strip().lower()


def _check(question: str | None, cases: list[dict]) -> str | None:
    question = (question or "").strip() or None
    if question is None:
        if cases:
            raise HTTPException(422, "Write the question these cases answer")
        return None
    if not MIN_CASES <= len(cases) <= MAX_CASES:
        raise HTTPException(422, f"A condition has {MIN_CASES} to {MAX_CASES} cases")
    seen = set()
    for c in cases:
        if not c["case_label"].strip():
            raise HTTPException(422, "Name every case, for example Yes and No")
        if _key(c["case_label"]) in seen:
            raise HTTPException(422, f"Two cases are called '{c['case_label'].strip()}'")
        seen.add(_key(c["case_label"]))
        if c["next_bfc_node_id"] is None and not ENDS_HERE_ALLOWED:
            raise HTTPException(422, f"Choose the next process of case '{c['case_label'].strip()}'")
    return question


def _lock(db: Session, node: BfcNode, next_ids: set[int]) -> dict[int, BfcNode]:
    """The deciding process and every next one, locked in id order in one statement: serialised with a retire of any of
    them (SR-5), and two saves that point at each other never wait on one another."""
    rows = db.scalars(select(BfcNode).where(BfcNode.project_id == node.project_id,
                                            BfcNode.bfc_node_id.in_(next_ids | {node.bfc_node_id}))
                      .order_by(BfcNode.bfc_node_id).with_for_update(of=BfcNode)
                      .execution_options(populate_existing=True))
    return {n.bfc_node_id: n for n in rows}


def _match(live: list[BfcNodeCase], cases: list[dict]) -> list[BfcNodeCase | None]:
    """The live row each sent case continues: by its label first, then by the id sent (a renamed case). Labels first means
    a rename never takes a label another live row still holds, so the unique index is never hit halfway."""
    by_label, by_id = {_key(r.case_label): r for r in live}, {r.bfc_node_case_id: r for r in live}
    out = [by_label.get(_key(c["case_label"])) for c in cases]
    taken = {r.bfc_node_case_id for r in out if r is not None}
    for i, c in enumerate(cases):
        row = by_id.get(c.get("bfc_node_case_id"))
        if out[i] is None and row is not None and row.bfc_node_case_id not in taken:
            out[i] = row
            taken.add(row.bfc_node_case_id)
    return out


def _retired_twin(db: Session, node_id: int, label: str) -> BfcNodeCase | None:
    """S1-7: naming a removed case again brings its row back, so a comparison follows it."""
    return db.scalars(select(BfcNodeCase).where(
        BfcNodeCase.bfc_node_id == node_id, ~BfcNodeCase.is_active,
        func.lower(func.btrim(BfcNodeCase.case_label)) == _key(label))
        .order_by(BfcNodeCase.bfc_node_case_id.desc()).limit(1)).first()


def save(db: Session, actor_id: int, node: BfcNode, row_version: int, question: str | None, cases: list[dict]) -> dict:
    """The whole decision at once: a case left out is removed, no question means "always". `cases`:
    {bfc_node_case_id?, case_label, next_bfc_node_id | None}, in display order."""
    question = _check(question, cases)
    locked = _lock(db, node, {c["next_bfc_node_id"] for c in cases if c["next_bfc_node_id"] is not None})
    lifecycle.check_live(node, row_version)
    if not node.is_process:
        raise HTTPException(422, "Only a process ends with a condition")
    for c in cases:
        if c["next_bfc_node_id"] is None:
            continue
        if c["next_bfc_node_id"] == node.bfc_node_id:
            raise HTTPException(422, "A case leads to another process, not back to the same one")
        n = locked.get(c["next_bfc_node_id"])
        if n is None or n.bfc_set_code != node.bfc_set_code \
                or not (n.is_active and n.is_process):
            raise HTTPException(422, f"Choose an active process of this chart for case '{c['case_label'].strip()}'")
    before = read(db, node)
    live = cases_from(db, [node.bfc_node_id])
    rows = _match(live, cases)
    kept = {r.bfc_node_case_id for r in rows if r is not None}
    for r in live:
        if r.bfc_node_case_id not in kept:
            lifecycle.retire_row(db, actor_id, r)
    db.flush()                                                  # removed labels are free before a row takes one
    for seq, (c, row) in enumerate(zip(cases, rows), 1):
        if row is None and (row := _retired_twin(db, node.bfc_node_id, c["case_label"])) is not None:
            lifecycle.relink(db, actor_id, row)
        if row is None:
            row = BfcNodeCase(project_id=node.project_id, bfc_node_id=node.bfc_node_id, bfc_set_code=node.bfc_set_code,
                              created_by=actor_id)
            db.add(row)
        new = {"seq_no": seq, "case_label": c["case_label"].strip(), "next_bfc_node_id": c["next_bfc_node_id"]}
        if any(getattr(row, k) != v for k, v in new.items()):
            for k, v in new.items():
                setattr(row, k, v)
            if row.bfc_node_case_id is not None:
                row.updated_by = actor_id
    node.decision_question, node.updated_by = question, actor_id
    flag_modified(node, "updated_by")                           # the decision's one version is its process's
    db.flush()
    after = read(db, node)
    audit.record(db, "STEP_DECISION_SAVED", actor_id=actor_id, project_id=node.project_id, target_table="bfc_node",
                 target_id=node.bfc_node_id, detail={
                     "question_changed": before["question"] != after["question"],
                     "before": _trail(before), "after": _trail(after)})
    db.commit()
    return read(db, node)


def _trail(d: dict) -> list[dict]:
    """R7: ids only, never the client's words."""
    return [{"id": c["bfc_node_case_id"], "next": c["next_node"]["bfc_node_id"] if c["next_node"] else None}
            for c in d["cases"]]


def broken(db: Session, project_id: int | None) -> list[dict]:
    """Must be empty: a live process with a question and fewer than two live cases, live cases without a question, or a
    live case that leads to a retired process — what the service holds and the database does not."""
    nxt = aliased(BfcNode)
    n = func.count(BfcNodeCase.bfc_node_case_id)
    to_retired = n.filter(nxt.is_active.is_(False))
    q = (select(BfcNode.bfc_node_id, BfcNode.hier_code, BfcNode.node_name, BfcNode.bfc_set_code)
         .outerjoin(BfcNodeCase, (BfcNodeCase.bfc_node_id == BfcNode.bfc_node_id) & BfcNodeCase.is_active)
         .outerjoin(nxt, nxt.bfc_node_id == BfcNodeCase.next_bfc_node_id)
         .where(BfcNode.is_active).group_by(BfcNode.bfc_node_id).order_by(BfcNode.bfc_node_id)
         .having((BfcNode.decision_question.is_not(None) & (n < MIN_CASES))
                 | (BfcNode.decision_question.is_(None) & (n > 0)) | (to_retired > 0)))
    if project_id is not None:
        q = q.where(BfcNode.project_id == project_id)
    return [dict(r) for r in db.execute(q).mappings()]
