import argparse
import sys

import hv_bench
from hv_bench import Bench
from hv_circuit import parse_value

STEPS = (20.0, 40.0, 60.0, 80.0, 100.0, 123.0)
RATIOS = (28.0, 37.0)
CYCLES = 70
SENSE_RESISTOR = "R7"
COLUMNS = (("HT", "ht", "%.0f V"), ("Flyback pulse", "pulse", "%.0f V"), ("TP4 peak", "tp4", "%.2f V"),
           ("TP10", "detector", "%.2f V"), ("J1 pin 9", "tertiary", "%.2f V"), ("TP7", "divider", "%.2f V"),
           ("HT current", "ht_ma", "%.0f mA"), ("Anode", "anode_kv", "%.1f kV"))


def models():
    part = hv_bench.measured_part()
    found = {"Assumed turns ratio of %.0f" % RATIOS[0]: {"hv_ratio": RATIOS[0]},
             "Turns ratio of the HR 7717 catalog, %.0f" % RATIOS[1]: {"hv_ratio": RATIOS[1]}}
    if part:
        found["Measured part"] = part
    return found


def readings(bench, ht, cycles=CYCLES):
    t = bench.run(ht=ht, cycles=cycles)
    pulse = t.high(bench.drain)
    return {"ht": ht, "pulse": pulse, "tp4": t.high(bench.j1["drain_sense"]), "detector": t.mean(bench.detector),
            "tertiary": t.mean(bench.j1["tertiary"]), "divider": t.mean(bench.j1["divider"]),
            "ht_ma": -1e3 * t.mean("i(vtbht)"), "anode_kv": 1e-3 * t.mean(bench.anode)}


def table(rows):
    lines = ["| " + " | ".join(title for title, _, _ in COLUMNS) + " |", "|" + " --- |" * len(COLUMNS)]
    for row in rows:
        lines.append("| " + " | ".join(form % row[key] for _, key, form in COLUMNS) + " |")
    return "\n".join(lines)


def documented(document):
    header = table([]).splitlines()[0]
    tables, rows = [], None
    for line in document.splitlines():
        if line == header:
            rows = []
            tables.append(rows)
        elif rows is not None and not line.startswith("|"):
            rows = None
        elif rows is not None and not line.startswith("| ---"):
            rows.append([cell.split()[0] for cell in line.strip("| ").split(" | ")])
    return tables


def fit_ratio(ht, pulse, anode, part=None):
    part = dict(part or {})
    gains = []
    for ratio in RATIOS:
        r = readings(Bench(**dict(part, hv_ratio=ratio)), ht)
        gains.append(1e3 * r["anode_kv"] / r["pulse"])
    low, high = gains
    return RATIOS[0] + (anode / pulse - low) * (RATIOS[1] - RATIOS[0]) / (high - low)


def fit_bleeder(anode, divider, sense_ohms):
    return sense_ohms * (anode / divider - 1.0)


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Expected readings for the first start of td-hv with JP1 closed.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("table", help="print the readings of each flyback model at each HT step")
    fit = commands.add_parser("fit", help="turn bench readings into values for measured.json")
    fit.add_argument("--ht", type=float, required=True, help="HT voltage of the reading, in volts")
    fit.add_argument("--pulse", type=float, required=True, help="peak of the flyback pulse at the drain, in volts")
    fit.add_argument("--anode", type=float, required=True, help="anode voltage from the probe, in volts")
    fit.add_argument("--divider", type=float, help="voltage at TP7, in volts")
    options = parser.parse_args(arguments)
    if options.command == "fit":
        part = hv_bench.measured_part()
        print('"hv_ratio": %.1f' % fit_ratio(options.ht, options.pulse, options.anode, part))
        if options.divider:
            sense_ohms = parse_value(hv_bench.netlist().components[SENSE_RESISTOR].value)
            print('"bleeder_ohms": %.3g' % fit_bleeder(options.anode, options.divider, sense_ohms))
        return 0
    for title, parameters in models().items():
        bench = Bench(**parameters)
        print("%s\n\n%s\n" % (title, table([readings(bench, ht) for ht in STEPS])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
