"""One-off for the first launch (history PS-6, PS-14): retires every live CRUD tick (entity and attribute) through the
normal lifecycle soft delete, each audited, and switches off org_impact_heatmap and stakeholder_engagement on the
company defaults and in every live project (reason "PS-6"). Idempotent — a rerun changes nothing and says so.
Run from backend/, as the app login, after alembic upgrade head:
    python -m scripts.apply_launch_scope --actor-email <active platform admin> --operator <your name>"""
import argparse

from database import SessionLocal
from services import launch_scope


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--actor-email", required=True)
    ap.add_argument("--operator", required=True)
    args = ap.parse_args()
    with SessionLocal() as db:
        out = launch_scope.apply(db, args.actor_email, args.operator)
    house = ", ".join(out["house_rules_off"]) or "nothing to switch"
    print(f"company defaults switched off: {house}")
    for row in out["projects"]:
        if row.get("skipped"):
            print(f"project {row['project_id']}: skipped, a request to remove it is open")
            continue
        rules = ", ".join(row["rules_off"]) or "none"
        print(f"project {row['project_id']}: {row['entity_ticks']} entity ticks and {row['attribute_ticks']} "
              f"attribute ticks retired; rules switched off: {rules}")
        for line in row["refused"]:
            print(f"project {row['project_id']}: REFUSED {line}")
    if any(row["refused"] for row in out["projects"]):
        raise SystemExit(1)            # a rule left on must not pass silently in a scripted run


if __name__ == "__main__":
    main()
