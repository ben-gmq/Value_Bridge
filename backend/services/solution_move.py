"""One-off (UF-3, UF-2): what the solutions say about systems moves onto the requirements and FRs, then the solutions retire.

Per project, in ONE transaction, in this order:
  1. each live BR gets the systems of its live, not rejected solutions, "not judged", with the old coverage and allocation
     notes in the reason. A BR retired with its step gets the same rows retired under its own stamp, so that restoring the
     step brings them back (step_retire.SAME_STAMP_BR_ROWS);
  2. an FR takes its solution's system where that solution has exactly one; every FR, live or retired, loses its solution (a
     retired one could never be restored otherwise);
  3. every risk loses its solution;
  4. every live row that splits or links a solution retires: benefit and wave shares, dependencies, BR and system links;
  5. nothing live may still point at a solution, or the whole project is undone; then the solutions retire and the
     component goes off.
Waves and benefits stay live. Nothing is hard-deleted, but there is no undo tool: the way back is a database backup.

What only a person can decide is listed, never guessed (LISTED). Idempotent: a project with nothing left to move is not
written at all. Stop the server first: the locks here cover the writers of a component, not a step being retired.
Called only by scripts/move_solutions.py."""
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from models import (Application, ApplicationSolution, AppUser, BenefitSolution, BrApplication, BrSolution,
                    BusinessRequirement, ChangeRequest, CrImpact, FrInterface, FunctionRequirement, Project,
                    ProjectComponent, Risk, Solution, SolutionDependency, SolutionPhase)
from services import access, audit, br_systems, components, launch_scope, lifecycle
from services.application import is_as_is_only

MOVED = "SOLUTIONS_MOVED"
REASON = "UF-3"
LINKS = (BenefitSolution, SolutionPhase, SolutionDependency, BrSolution, ApplicationSolution)
REASON_MAX = 4000                      # schemas.scope.BrSystemIn.fit_reason
LISTED = {
    "several_systems": "Solution with several systems: its function requirements are left without a system",
    "no_system": "Solution with no system: nothing to copy",
    "rejected": "Rejected solution: its systems are not copied; its function requirements now count in effort, so retire them or "
                "name a system the requirement marks not used",
    "retired_solution": "Function requirement under a solution retired earlier: left without a system",
    "as_is_only": "System marked as-is only: not set on the function requirement",
    "interface_incomplete": "Interface function requirement without a source and a target",
    "no_system_needed": "Requirement marked no system needed: its solution's systems are not copied",
    "removed_before": "System someone already removed from the requirement: not named again",
    "notes_not_copied": "Old solution notes left on the retired solution link: someone had already decided about the system",
    "long_note": f"Reason over {REASON_MAX} characters: shorten it before the row can be saved again on screen",
    "retired_with_step": "Requirement retired with its step, on a solution retired later: no system copied",
    "change_requests": "Open change request that traces to a solution",
}


def _all(db: Session, model, project_id: int, *where) -> list:
    return list(db.scalars(select(model).where(model.project_id == project_id, *where)
                           .order_by(model.__mapper__.primary_key[0])))


class _Move:
    def __init__(self, db: Session, actor: AppUser, project: Project, operator: str):
        self.db, self.actor_id, self.pid, self.at = db, actor.app_user_id, project.project_id, datetime.now(UTC)
        self.detail = {"reason": REASON, "operator": operator}
        self.counts: dict[str, int] = defaultdict(int)
        self.listed: dict[str, list[str]] = {k: [] for k in LISTED}
        self.solutions = {s.solution_id: s for s in _all(db, Solution, self.pid)}
        self.systems: dict[int, list[tuple[Application, str | None]]] = defaultdict(list)     # live solution → its systems
        for link, app in db.execute(
                select(ApplicationSolution, Application)
                .join(Application, Application.application_id == ApplicationSolution.application_id)
                .where(ApplicationSolution.project_id == self.pid, ApplicationSolution.is_active, Application.is_active)
                .order_by(Application.application_code)):
            self.systems[link.solution_id].append((app, link.allocation_note))

    def _updated(self, row, **previous) -> None:
        row.updated_by = self.actor_id
        audit.record(self.db, "RECORD_UPDATED", actor_id=self.actor_id, project_id=self.pid,
                     target_table=row.__table__.name, target_id=lifecycle.pk(row),
                     detail={"label": lifecycle.label(row), **previous, **self.detail})

    # ---- 1 ----------------------------------------------------------------------------------------------------------
    def copy_to_requirements(self) -> None:
        wanted: dict[tuple[int, int], tuple[BusinessRequirement, Application, list[str]]] = {}
        rows = self.db.execute(
            select(BrSolution, BusinessRequirement).join(BusinessRequirement, BusinessRequirement.br_id == BrSolution.br_id)
            .where(BrSolution.project_id == self.pid).order_by(BusinessRequirement.br_number, BrSolution.solution_id)).all()
        for link, br in rows:
            sol = self.solutions[link.solution_id]
            with_its_step = not br.is_active and not link.is_active and link.deleted_at == br.deleted_at
            if with_its_step and not sol.is_active and not sol.is_rejected and self.systems[sol.solution_id]:
                self.listed["retired_with_step"].append(f"{br.br_number}: {sol.solution_number}")
            if not (link.is_active and br.is_active or with_its_step) or not sol.is_active or sol.is_rejected:
                continue
            for app, allocation in self.systems[sol.solution_id]:
                notes = [n.strip() for n in (link.coverage_note, allocation) if n and n.strip()]
                reasons = wanted.setdefault((br.br_id, app.application_id), (br, app, []))[2]
                reasons += [f"{sol.solution_number}: {n}" for n in notes]
        if not wanted:
            return
        fit = br_systems.not_judged(self.db, self.pid)
        have = {(r.br_id, r.application_id): r for r in _all(self.db, BrApplication, self.pid)}
        for key, (br, app, reasons) in wanted.items():
            pair, row = f"{br.br_number} ↔ {app.application_code}", have.get(key)
            if reasons and (row is not None or br.no_system_needed):
                self.listed["notes_not_copied"].append(f"{pair}: {', '.join(sorted({r.split(':')[0] for r in reasons}))}")
            if row is not None:                                # someone already named it: their verdict stands
                if br.is_active and not row.is_active:
                    self.listed["removed_before"].append(pair)
                continue
            if br.no_system_needed:
                self.listed["no_system_needed"].append(pair)
                continue
            reason = "\n".join(reasons) or None
            if reason and len(reason) > REASON_MAX:
                self.listed["long_note"].append(pair)
            row = BrApplication(project_id=self.pid, br_id=br.br_id, application_id=app.application_id,
                                fit_code_id=fit.code_id, fit_behaviour=fit.behaviour_code,
                                fit_reason=reason, created_by=self.actor_id)
            if not br.is_active:
                lifecycle.soft_delete(row, self.actor_id, br.deleted_at)
            self.db.add(row)
            self.counts["requirement_systems" if br.is_active else "requirement_systems_retired"] += 1

    # ---- 2 ----------------------------------------------------------------------------------------------------------
    def move_frs(self) -> dict[int, list[str]]:
        """Returns solution → the FRs left without a system, for the list."""
        left: dict[int, list[str]] = defaultdict(list)
        complete = set(self.db.scalars(select(FrInterface.fr_id).where(FrInterface.project_id == self.pid,
                                                                       FrInterface.is_active)))
        for fr in _all(self.db, FunctionRequirement, self.pid, FunctionRequirement.solution_id.is_not(None)):
            sol = self.solutions[fr.solution_id]
            systems = self.systems[sol.solution_id] if sol.is_active and not sol.is_rejected else []
            name = fr.fr_number + ("" if fr.is_active else " (retired)")
            if fr.fr_type_behaviour == "INTERFACE":            # it has a source and a target, never a system of its own
                if fr.is_active and fr.fr_id not in complete:
                    self.listed["interface_incomplete"].append(name)
            elif fr.application_id is not None:                # someone already chose one
                pass
            elif len(systems) != 1:
                if sol.is_active:
                    left[sol.solution_id].append(name)
                else:
                    self.listed["retired_solution"].append(f"{name}: {sol.solution_number}")
            elif is_as_is_only(systems[0][0]):
                self.listed["as_is_only"].append(f"{name} ({systems[0][0].application_code})")
            else:
                fr.application_id = systems[0][0].application_id
                self.counts["fr_systems"] += 1
            fr.solution_id = None
            self.counts["frs_cleared"] += 1
            self._updated(fr, previous_solution=sol.solution_number)
        return left

    # ---- 3, 4 -------------------------------------------------------------------------------------------------------
    def clear_risks(self) -> None:
        for risk in _all(self.db, Risk, self.pid, Risk.solution_id.is_not(None)):
            number = self.solutions[risk.solution_id].solution_number
            risk.solution_id = None
            self.counts["risks_cleared"] += 1
            self._updated(risk, previous_solution=number)

    def _retire(self, model) -> None:
        for row in _all(self.db, model, self.pid, model.is_active):
            lifecycle.retire_row(self.db, self.actor_id, row, at=self.at, detail=self.detail)
            self.counts[model.__tablename__] += 1
        self.db.flush()

    # ---- 5 ----------------------------------------------------------------------------------------------------------
    def still_pointing(self) -> list[str]:
        """Read from the foreign keys themselves (lifecycle.LINKS), so a table added later is caught too."""
        out = []
        for link in lifecycle.dependents_of(Solution):
            for col in (getattr(link.child, c) for c, p in link.pairs if p == "solution_id"):
                n = self.db.scalar(select(func.count()).select_from(link.child).where(
                    link.child.project_id == self.pid, link.child.is_active, col.is_not(None)))
                if n:
                    out.append(f"{n} {link.child.__tablename__}")
        return out

    # ---- the list ---------------------------------------------------------------------------------------------------
    def list_solutions(self, left: dict[int, list[str]]) -> None:
        brs: dict[int, list[str]] = defaultdict(list)
        for sid, number in self.db.execute(
                select(BrSolution.solution_id, BusinessRequirement.br_number)
                .join(BusinessRequirement, BusinessRequirement.br_id == BrSolution.br_id)
                .where(BrSolution.project_id == self.pid, BrSolution.is_active).order_by(BusinessRequirement.br_number)):
            brs[sid].append(number)
        for sid, sol in self.solutions.items():
            systems = self.systems[sid]
            if not sol.is_active or (len(systems) == 1 and not sol.is_rejected):
                continue
            kind = "rejected" if sol.is_rejected else "several_systems" if systems else "no_system"
            parts = [f"{word} {', '.join(names)}" for word, names in (
                ("systems", [a.application_code for a, _ in systems]), ("requirements", brs[sid]),
                ("function requirements", left[sid])) if names]
            self.listed[kind].append(sol.solution_number + (f": {'; '.join(parts)}" if parts else ""))

    def list_change_requests(self) -> None:
        self.listed["change_requests"] += self.db.scalars(
            select(ChangeRequest.cr_number).join(CrImpact, CrImpact.change_request_id == ChangeRequest.change_request_id)
            .where(CrImpact.project_id == self.pid, CrImpact.is_active, CrImpact.impacted_solution_id.is_not(None),
                   ChangeRequest.is_active, ChangeRequest.status_behaviour.in_(("OPEN", "PRICED", "DEFERRED")))
            .distinct().order_by(ChangeRequest.cr_number))

    def run(self) -> None:
        self.copy_to_requirements()
        left = self.move_frs()
        self.list_solutions(left)                              # before the links it reads retire
        self.clear_risks()
        self.db.flush()
        for model in LINKS:
            self._retire(model)
        pointing = self.still_pointing()
        if pointing:
            raise HTTPException(409, f"still pointing at a solution: {', '.join(pointing)}")
        self._retire(Solution)
        if self.counts:
            self.list_change_requests()


def _project(db: Session, actor: AppUser, project: Project, operator: str, check: bool) -> dict:
    """Leaves nothing uncommitted behind: the project is moved whole, or not at all."""
    pid = project.project_id
    out = {"project_id": pid, "counts": {}, "listed": {}, "switched_off": False, "skipped": False, "refused": None}
    try:
        if not access.hold_for_script(db, pid):                                    # B12: run it again if cancelled
            db.rollback()
            return {**out, "skipped": True}
        # every write to a component holds these rows FOR SHARE, so it waits for this transaction (and this one for it)
        db.execute(select(ProjectComponent.project_component_id).where(ProjectComponent.project_id == pid)
                   .order_by(ProjectComponent.project_component_id).with_for_update())
        move = _Move(db, actor, project, operator)
        move.run()
        on = components.enabled(db, pid)
        out.update(counts=dict(move.counts), listed={k: v for k, v in move.listed.items() if v},
                   switched_off="SOLUTION" in on)
        if check or not (move.counts or out["switched_off"]):
            db.rollback()
            return out
        audit.record(db, MOVED, actor_id=actor.app_user_id, project_id=pid,
                     detail={"counts": out["counts"], "listed": out["listed"], "component_off": out["switched_off"],
                             "reason": REASON, **launch_scope._who(operator)})
        if out["switched_off"]:                      # the normal switch, which re-proves no live solution; it commits
            wanted = on - {"SOLUTION"}
            preview = components.set_components(db, actor, project, wanted, None)
            components.set_components(db, actor, project, wanted, preview["confirm_hash"])
        else:
            db.commit()
        return out
    except HTTPException as e:
        db.rollback()
        return {**out, "counts": {}, "listed": {}, "switched_off": False, "refused": str(e.detail)}
    except SQLAlchemyError as e:                     # the other projects still run; no row values in the message
        db.rollback()
        constraint = getattr(getattr(getattr(e, "orig", None), "diag", None), "constraint_name", None)
        return {**out, "counts": {}, "listed": {}, "switched_off": False,
                "refused": f"database error {type(e).__name__}{f' ({constraint})' if constraint else ''}"}


def apply(db: Session, actor_email: str, operator: str, check: bool = False) -> Iterator[dict]:
    """`check`: does everything, reports it, and rolls each project back. One result per project as it finishes, so what is
    listed for a person is shown even when a later project fails."""
    operator = (operator or "").strip()
    if not operator:
        raise SystemExit("--operator names the person running this")
    actor = launch_scope._actor(db, actor_email)
    projects = db.scalars(select(Project).order_by(Project.project_id)).all()
    return (_project(db, actor, p, operator, check) for p in projects)
