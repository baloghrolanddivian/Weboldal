"""Import colour-specific warehouse sizes from the supplied ERP workbook."""

import argparse
import json
import re
from pathlib import Path

from openpyxl import load_workbook


# Explicit ERP-to-board names; composite colours remain separate materials.
COLOUR_NAMES = {
    "ANK": "Antracit",
    "KTL": "Canyon",
    "PTL": "Petra",
    "RST": "Rusztikus sötét tölgy",
    "SOL": "Sonoma",
}
DIMENSION = re.compile(r"(?<!\d)(\d{2,4})\s*[xX×*]\s*(\d{2,4})(?!\d)")


def import_sizes(source: Path) -> tuple[list[dict], int]:
    workbook = load_workbook(source, read_only=True, data_only=True)
    sizes = {}
    count = 0
    try:
        for sheet in workbook:
            rows = sheet.iter_rows(values_only=True)
            headers = next(rows, ())
            required = ("Alkatr.-szám", "Alkatr.-leírás", "Alkatr.-Család", "SZIN", "SZIN.Desc")
            if not all(name in headers for name in required):
                continue
            columns = {name: headers.index(name) for name in required}
            for row_number, row in enumerate(rows, 2):
                if not any(value is not None and value != "" for value in row):
                    continue
                values = {name: str(row[index] or "").strip() for name, index in columns.items()}
                part_match = DIMENSION.search(values["Alkatr.-szám"])
                description_match = DIMENSION.search(values["Alkatr.-leírás"])
                if not part_match or not description_match or part_match.groups() != description_match.groups():
                    raise ValueError(f"{sheet.title}!{row_number}: missing or conflicting dimensions")
                code, name = values["SZIN"], values["SZIN.Desc"]
                if not code or not name:
                    raise ValueError(f"{sheet.title}!{row_number}: missing colour")
                width, height = map(int, part_match.groups())
                key = (code, width, height)
                count += 1
                if key not in sizes:
                    sizes[key] = {"width": width, "height": height, "colour": COLOUR_NAMES.get(code, name),
                                  "colour_code": code, "colour_name": name, "source": source.name,
                                  "source_rows": [], "part_numbers": [], "families": []}
                sizes[key]["source_rows"].append(row_number)
                sizes[key]["part_numbers"].append(values["Alkatr.-szám"])
                family = values["Alkatr.-Család"]
                if family and family not in sizes[key]["families"]:
                    sizes[key]["families"].append(family)
                    sizes[key]["families"].sort(key=str.casefold)
        if not sizes:
            raise ValueError("No warehouse sizes found in the workbook")
    finally:
        workbook.close()
    return sorted(sizes.values(), key=lambda item: (item["colour"].casefold(), item["width"], item["height"])), count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "data/korpusz-alkatresz-meretek.json")
    args = parser.parse_args()
    sizes, rows = import_sizes(args.source)
    args.output.write_text(json.dumps(sizes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Imported {rows} rows, {len(sizes)} unique colour/size pairs, {len({item['colour'] for item in sizes})} colours.")
