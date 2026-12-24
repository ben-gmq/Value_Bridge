"""How source.json was made: reads the demo upload files (made-up data, "004_Upload_Files") and keeps what the level-5
sample is built from. Only needed again if those files change:
    ./venv/bin/python seeds/level5_sample/extract_source.py <folder of the upload files>"""
import json
import sys
from pathlib import Path

import openpyxl

SCREEN_LIST = "00_screen_entry_list.xlsx"
OUT = Path(__file__).with_name("source.json")


def main(folder: Path) -> None:
    def rows(file: str, sheet: str) -> list[tuple]:
        return list(openpyxl.load_workbook(folder / file)[sheet].iter_rows(values_only=True))

    data = {
        "note": "SAMPLE DATA, made up: Sample Motors Thailand.",
        "functions": [{"code": r[1], "name": r[2]} for r in rows(SCREEN_LIST, "1_業務機能")[1:]],
        "units": [{"code": r[1], "name": r[2]} for r in rows(SCREEN_LIST, "2_部署")[1:]],
        "roles": [{"code": r[1], "name": r[2], "unit": r[3]} for r in rows(SCREEN_LIST, "3_役職")[1:]],
        "systems": [{"code": r[1], "name": r[2]} for r in rows(SCREEN_LIST, "4_システム")[1:]],
    }
    for key, sheet in (("entities", "Data entities"), ("fields", "Data fields")):
        table = rows("01_data_model.xlsx", sheet)
        codes = table[0][1:]
        data[key] = [{k: v for k, v in zip(codes, r[1:]) if v is not None} for r in table[2:]]
    data["flows"] = []
    for file in sorted((folder / "02_process_flows").glob("*.json")):
        flow = json.loads(file.read_text(encoding="utf-8"))
        steps = [{k: v for k, v in s.items() if k not in ("br_number", "hier_code", "row_version", "source_ref")}
                 for s in flow["steps"]]
        data["flows"].append({"parent": flow["parent"]["hier_code"],
                              "external_entities": flow["external_entities"], "steps": steps})
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in data.items()}, "steps:", sum(len(f["steps"]) for f in data["flows"]))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
