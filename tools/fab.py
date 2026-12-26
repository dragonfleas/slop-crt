import argparse
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(ROOT, "td-rgbinput", "sim"))

import kicad                          # noqa: E402
from ngspice import find_kicad_bin    # noqa: E402

BOARDS = ("td-hv", "td-rgbinput")
LAYERS = "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
FIELDS = ("Reference", "Value", "Footprint", "${QUANTITY}", "Manufacturer", "MPN", "Digikey", "${DNP}")
LABELS = ("refs", "value", "footprint", "quantity", "manufacturer", "mpn", "digikey", "dnp")
GROUP_BY = ("Value", "Footprint", "MPN", "${DNP}")
ORDERED = ("manufacturer", "mpn", "digikey")
NO_PART_FOOTPRINTS = ("MountingHole:", "Jumper:SolderJumper")
GENERATED_BY = "tools/fab.py"


def path(board, extension):
    return os.path.join(ROOT, board, board + extension)


def cli(*arguments):
    command = [os.path.join(find_kicad_bin(), "kicad-cli")] + list(arguments)
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError("%s\n%s%s" % (" ".join(command), done.stdout, done.stderr))


def ordering(board):
    with open(os.path.join(ROOT, board, "ordering.json"), encoding="utf-8") as f:
        return json.load(f)


def lines(board):
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, "bom.csv")
        cli("sch", "export", "bom", "--fields", ",".join(FIELDS), "--labels", ",".join(LABELS), "--group-by",
            ",".join(GROUP_BY), "--ref-delimiter", " ", "--ref-range-delimiter", "", "-o", out, path(board, ".kicad_sch"))
        with open(out, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    for row in rows:
        row["refs"] = row["refs"].split()
        row["quantity"] = int(row["quantity"])
    return rows


class Bill:
    def __init__(self, board):
        self.board = board
        self.ordering = ordering(board)
        self.parts, self.not_fitted, self.elsewhere, self.no_part, self.incomplete = [], [], [], [], []
        elsewhere = self.ordering.get("elsewhere", {})
        for row in lines(board):
            if row["dnp"]:
                self.not_fitted.append(row)
            elif row["footprint"].startswith(NO_PART_FOOTPRINTS):
                self.no_part.append(row)
            elif all(ref in elsewhere for ref in row["refs"]):
                self.elsewhere.append(row)
            elif all(row[name].strip() for name in ORDERED):
                self.parts.append(row)
            else:
                self.incomplete.append(row)
        listed = set(self.references())
        for ref, part in kicad.export_netlist(path(board, ".kicad_sch")).components.items():
            if part.dnp and ref not in listed:
                self.not_fitted.append({"refs": [ref], "value": part.value, "quantity": 1})

    def references(self):
        rows = self.parts + self.not_fitted + self.elsewhere + self.no_part + self.incomplete
        return [ref for row in rows for ref in row["refs"]]

    def accessories(self):
        return self.ordering.get("accessories", [])

    def order(self, boards=1):
        totals, references = {}, {}
        for row in self.parts:
            key = (row["digikey"], row["mpn"])
            totals[key] = totals.get(key, 0) + row["quantity"] * boards
            references.setdefault(key, []).extend(row["refs"])
        for extra in self.accessories():
            key = (extra["digikey"], extra["mpn"])
            totals[key] = totals.get(key, 0) + extra["quantity"] * (1 if extra.get("once") else boards)
            references.setdefault(key, []).append("for " + extra["for"])
        return [(totals[key], key[0], key[1], " ".join(references[key])) for key in totals]

    def markdown(self):
        o = self.ordering
        out = ["# %s bill of materials" % self.board, "",
               "Revision %s. `%s` writes this file from the schematic and from `ordering.json`. "
               "The part numbers and the stock notes were read at Digi-Key on %s." % (o["revision"], GENERATED_BY, o["checked"]),
               "", "## Parts", "",
               "| Quantity | References | Value | Manufacturer | Part number | Digi-Key number |",
               "| --- | --- | --- | --- | --- | --- |"]
        for row in self.parts:
            out.append("| %d | %s | %s | %s | %s | %s |" % (row["quantity"], ", ".join(row["refs"]), row["value"],
                                                           row["manufacturer"], row["mpn"], row["digikey"]))
        if self.not_fitted:
            out += ["", "## Not fitted", "", "| References | Value |", "| --- | --- |"]
            out += ["| %s | %s |" % (", ".join(row["refs"]), row["value"]) for row in self.not_fitted]
        if self.elsewhere:
            out += ["", "## Other sources", "", "| Reference | Part |", "| --- | --- |"]
            out += ["| %s | %s |" % (ref, o["elsewhere"][ref]) for row in self.elsewhere for ref in row["refs"]]
        if self.accessories():
            out += ["", "## Accessories", "", "The schematic does not carry these parts.", "",
                    "| Quantity | For | Part | Manufacturer | Part number | Digi-Key number |",
                    "| --- | --- | --- | --- | --- | --- |"]
            out += ["| %d | %s | %s | %s | %s | %s |" % (e["quantity"], ", ".join(e["for"].split()), e["description"], e["manufacturer"],
                                                        e["mpn"], e["digikey"]) for e in self.accessories()]
        if o.get("notes"):
            out += ["", "## Notes", "", "| References | Note |", "| --- | --- |"]
            out += ["| %s | %s |" % (", ".join(refs.split()), note) for refs, note in o["notes"].items()]
        return "\n".join(out) + "\n"


def check(board):
    bill = Bill(board)
    faults = ["%s has no manufacturer, part number or Digi-Key number" % " ".join(row["refs"]) for row in bill.incomplete]
    report = kicad.design_rule_check(path(board, ".kicad_pcb"))
    accepted = set(bill.ordering.get("accepted_rule_errors", []))
    faults += ["unconnected: " + v["description"] for v in report.get("unconnected_items", [])]
    faults += ["layout differs from the schematic: " + v["description"] for v in report.get("schematic_parity", [])]
    faults += ["design rule: " + v["description"] for v in report.get("violations", [])
               if v["severity"] == "error" and v["type"] not in accepted]
    return faults


def write_csv(name, header, rows):
    with open(name, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def export(board, boards=1):
    bill = Bill(board)
    out = os.path.join(ROOT, board, "fab")
    gerbers = os.path.join(out, "gerbers")
    os.makedirs(gerbers, exist_ok=True)
    for name in os.listdir(gerbers):
        os.remove(os.path.join(gerbers, name))
    pcb = path(board, ".kicad_pcb")
    cli("pcb", "export", "gerbers", "--check-zones", "-l", LAYERS, "-o", gerbers + os.sep, pcb)
    cli("pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm", "--excellon-separate-th", "-o",
        gerbers + os.sep, pcb)
    stem = os.path.join(out, "%s-%s" % (board, bill.ordering["revision"]))
    with zipfile.ZipFile(stem + "-gerbers.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(os.listdir(gerbers)):
            archive.write(os.path.join(gerbers, name), name)
    cli("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp", "-o",
        stem + "-positions.csv", pcb)
    write_csv(stem + "-bom.csv", ("Quantity", "References", "Value", "Footprint", "Manufacturer", "Part number",
                                  "Digi-Key number"),
              [(row["quantity"], " ".join(row["refs"]), row["value"], row["footprint"], row["manufacturer"], row["mpn"],
                row["digikey"]) for row in bill.parts])
    write_csv(stem + "-digikey.csv", ("Quantity", "Digi-Key Part Number", "Manufacturer Part Number",
                                      "Customer Reference"), bill.order(boards))
    return out


def write_bill(board):
    with io.open(os.path.join(ROOT, board, "BOM.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(Bill(board).markdown())


def main():
    parser = argparse.ArgumentParser(description="Check a board and write its ordering files.")
    parser.add_argument("board", choices=BOARDS)
    parser.add_argument("--boards", type=int, default=1, help="number of boards that the Digi-Key file covers")
    arguments = parser.parse_args()
    faults = check(arguments.board)
    if faults:
        sys.exit("\n".join(faults))
    write_bill(arguments.board)
    print(export(arguments.board, arguments.boards))


if __name__ == "__main__":
    main()
