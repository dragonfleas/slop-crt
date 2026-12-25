"""Export and read the board's netlist with kicad-cli, so that the simulation
is built from the schematic itself. Also runs KiCad's design rule check on the layout."""
import json
import os
import re
import subprocess
import tempfile

from ngspice import find_kicad_bin

_TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()"]+')


def _parse(text):
    stack = [[]]
    for m in _TOKEN.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif t[0] == '"':
            stack[-1].append(re.sub(r"\\(.)", r"\1", t[1:-1]))
        else:
            stack[-1].append(t)
    return stack[0][0]


def _kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def _val(node, name, default=None):
    for c in node:
        if isinstance(c, list) and c and c[0] == name:
            return c[1] if len(c) > 1 else default
    return default


class Component:
    def __init__(self, ref, value, part, footprint, sheet, dnp):
        self.ref, self.value, self.part, self.footprint, self.sheet, self.dnp = ref, value, part, footprint, sheet, dnp
        self.pins = {}       # pin number -> net name
        self.functions = {}  # pin number -> pin name from the symbol

    def __repr__(self):
        return "<%s %s>" % (self.ref, self.value)


class Netlist:
    def __init__(self, text):
        root = _parse(text)
        self.components = {}
        for c in _kids(_kids(root, "components")[0], "comp"):
            props = {_val(p, "name"): _val(p, "value") for p in _kids(c, "property")}
            lib = _kids(c, "libsource")[0]
            sheet = _val(_kids(c, "sheetpath")[0], "names")
            self.components[_val(c, "ref")] = Component(_val(c, "ref"), _val(c, "value"), _val(lib, "part"),
                                                        _val(c, "footprint", ""), sheet, "dnp" in props)
        self.nets = {}
        for n in _kids(_kids(root, "nets")[0], "net"):
            name = _val(n, "name")
            self.nets[name] = []
            for node in _kids(n, "node"):
                ref, pin = _val(node, "ref"), _val(node, "pin")
                self.nets[name].append((ref, pin))
                self.components[ref].pins[pin] = name
                self.components[ref].functions[pin] = _val(node, "pinfunction", "")

    def net_of(self, ref, pin):
        return self.components[ref].pins[str(pin)]

    def by_value(self, prefix):
        return sorted((c for c in self.components.values() if c.value.startswith(prefix)), key=lambda c: c.ref)

    def between(self, net_a, net_b, prefix=""):
        """Two-pin parts that connect the two nets."""
        return [c for c in self.components.values() if c.ref.startswith(prefix) and len(c.pins) == 2
                and set(c.pins.values()) == {net_a, net_b}]


def export_netlist(schematic):
    """Run kicad-cli on a schematic and return its parsed netlist."""
    cli = os.path.join(find_kicad_bin(), "kicad-cli")
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "board.net")
        proc = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", out, schematic],
                              capture_output=True, text=True)
        if not os.path.exists(out):
            raise RuntimeError("kicad-cli netlist export failed:\n" + proc.stdout + proc.stderr)
        with open(out, encoding="utf-8") as f:
            return Netlist(f.read())


def design_rule_check(board):
    """Run KiCad's design rule check on a layout, with the comparison against its schematic.

    Returns the report: lists under "violations", "unconnected_items" and "schematic_parity"."""
    cli = os.path.join(find_kicad_bin(), "kicad-cli")
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "drc.json")
        proc = subprocess.run([cli, "pcb", "drc", "--schematic-parity", "--severity-all", "--format", "json", "-o", out, board],
                              capture_output=True, text=True)
        if not os.path.exists(out):
            raise RuntimeError("kicad-cli design rule check failed:\n" + proc.stdout + proc.stderr)
        with open(out, encoding="utf-8") as f:
            return json.load(f)
