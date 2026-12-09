"""Read-only AST audit of an OpenFocus checkout for liquid-glass migration planning.

Usage:
    python tools/audit_openfocus.py <path-to-OpenFocus> [--out docs]

Walks the target's Python sources (stdlib ``ast`` only, nothing is imported or
executed), and writes:

* ``OPENFOCUS_AUDIT.md``            -- human-readable report
* ``openfocus_widget_inventory.json`` -- machine-readable inventory

Counts only names imported from ``PyQt6.QtWidgets`` (instantiations included),
custom QWidget subclasses (including subclasses of custom widgets), and the
``setObjectName``/``setProperty`` conventions behind ``openfocus ctl``
(``controlId`` in particular). Priorities P0/P1/P2 follow docs/internal/SPEC.md Milestone 1.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Milestone-1 priority buckets (SPEC section 2, Milestone 1).
P0 = {
    "QMainWindow", "QMenuBar", "QMenu", "QToolBar", "QStatusBar", "QSplitter",
    "QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QSlider",
    "QComboBox", "QSpinBox", "QDoubleSpinBox", "QProgressBar", "QTabWidget",
    "QTabBar", "QListWidget", "QGroupBox", "QLabel", "QLineEdit", "QScrollArea",
    "QScrollBar", "QDialog", "QDialogButtonBox", "QMessageBox", "QProgressDialog",
    "QToolTip",
}
P1 = {
    "QTableWidget", "QTableView", "QTreeWidget", "QTreeView", "QTextEdit",
    "QPlainTextEdit", "QStackedWidget", "QFrame", "QDockWidget", "QFileDialog",
    "QColorDialog",
}
P2 = {
    "QDial", "QLCDNumber", "QDateEdit", "QTimeEdit", "QDateTimeEdit",
    "QCalendarWidget", "QFontComboBox", "QKeySequenceEdit", "QCommandLinkButton",
    "QToolBox", "QWizard", "QMdiArea", "QMdiSubWindow", "QRubberBand",
    "QSizeGrip", "QInputDialog", "QFontDialog",
}
# Abstract Qt widget bases: subclasses are widgets even though the base itself is
# never instantiated directly.
ABSTRACT_WIDGETS = {
    "QWidget", "QAbstractButton", "QAbstractSlider", "QAbstractScrollArea",
    "QAbstractItemView", "QAbstractSpinBox", "QGraphicsView", "QOpenGLWidget",
}
WIDGET_LIKE = P0 | P1 | P2 | ABSTRACT_WIDGETS
SKIP_DIRS = {".git", "__pycache__", "node_modules", "build", "dist", ".venv", "venv"}


def priority(cls: str) -> str:
    if cls in P0:
        return "P0"
    if cls in P1:
        return "P1"
    if cls in P2:
        return "P2"
    if cls in ABSTRACT_WIDGETS:
        return "base"
    return "P3"  # used by OpenFocus but outside the SPEC buckets: map before migrating


def scan(root: Path) -> dict:
    files = [p for p in root.rglob("*.py") if not any(part in SKIP_DIRS for part in p.parts)]
    counts: Counter[str] = Counter()
    other_counts: Counter[str] = Counter()
    sites: dict[str, list[str]] = defaultdict(list)
    class_defs: list[dict] = []
    object_names: Counter[str] = Counter()
    properties: Counter[str] = Counter()
    qss_selectors: Counter[str] = Counter()
    ctl_hits: list[str] = []
    parse_errors: list[str] = []

    def note(cls: str, where: str, target: Counter) -> None:
        target[cls] += 1
        if target is counts and len(sites[cls]) < 8:
            sites[cls].append(where)

    for path in sorted(files):
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError as e:  # pragma: no cover - defensive
            parse_errors.append(f"{rel}: {e}")
            continue
        # Names this file imported from QtWidgets: only these are counted when used,
        # so QColor/QPointF/etc. from QtGui/QtCore never pollute the widget inventory.
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "QtWidgets" in node.module:
                imported.update(a.asname or a.name for a in node.names)
            elif isinstance(node, ast.Import):
                imported.update(a.asname or a.name.split(".")[0] for a in node.names if "QtWidgets" in a.name)
        for node in ast.walk(tree):
            loc = f"{rel}:{node.lineno}" if hasattr(node, "lineno") else rel
            if isinstance(node, ast.ImportFrom) and node.module and "QtWidgets" in node.module:
                for alias in node.names:
                    name = alias.name
                    note(name, loc, counts if name in WIDGET_LIKE else other_counts)
            elif isinstance(node, ast.ClassDef):
                bases = [
                    b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""
                    for b in node.bases
                ]
                class_defs.append({"class": node.name, "bases": [b for b in bases if b], "where": loc})
            elif isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                if isinstance(func, ast.Name) and func.id in imported and func.id in WIDGET_LIKE:
                    note(func.id, loc, counts)
                elif isinstance(func, ast.Attribute) and called in WIDGET_LIKE and (
                    isinstance(func.value, ast.Name) and func.value.id in ("QtWidgets", "Widgets")
                ):
                    note(called, loc, counts)
                if isinstance(func, ast.Attribute) and func.attr in ("setObjectName", "setProperty") and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        if func.attr == "setObjectName":
                            object_names[first.value] += 1
                        else:
                            properties[first.value] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if "{" in text and ("QWidget" in text or re.search(r"\n\s*Q[A-Z]\w*\s*[^{]*\{", text)):
                    for sel in re.findall(r"(?m)^\s*((?:Q[\w:.-]+|#[\w-]+)(?:\s*,\s*(?:Q[\w:.-]+|#[\w-]+))*)\s*\{", text):
                        qss_selectors[sel.strip()] += 1
                if "controlId" in text:
                    ctl_hits.append(loc)

    # Custom widgets: direct Qt-widget subclasses, then transitive closure over
    # subclasses of custom widgets (Canvas(QWidget) -> RetouchCanvas(Canvas)).
    widget_class_names = set(ABSTRACT_WIDGETS) | (P0 | P1 | P2)
    custom: list[dict] = []
    changed = True
    remaining = list(class_defs)
    while changed:
        changed = False
        for cd in list(remaining):
            if any(b in widget_class_names for b in cd["bases"]):
                custom.append(cd)
                widget_class_names.add(cd["class"])
                remaining.remove(cd)
                changed = True

    locales = sorted(p.name for p in (root / "locales").glob("*")) if (root / "locales").is_dir() else []
    inventory = {
        "root": root.name,
        "files_scanned": len(files),
        "parse_errors": parse_errors,
        "qt_widgets": [
            {"class": cls, "priority": priority(cls), "count": n, "sites": sites[cls]}
            for cls, n in counts.most_common()
        ],
        "other_qt_widgets_module": dict(other_counts.most_common()),
        "custom_widgets": sorted(custom, key=lambda d: (d["where"], d["class"])),
        "object_names": dict(object_names.most_common()),
        "dynamic_properties": dict(properties.most_common()),
        "qss_selectors": dict(qss_selectors.most_common()),
        "control_id_sites": sorted(set(ctl_hits)),
        "locales": locales,
    }
    found = set(counts)
    inventory["spec_coverage"] = {
        "P0": {"found": sorted(P0 & found), "absent": sorted(P0 - found)},
        "P1": {"found": sorted(P1 & found), "absent": sorted(P1 - found)},
        "P2": {"found": sorted(P2 & found), "absent": sorted(P2 - found)},
        "unbucketed_used": sorted(c for c in found if priority(c) == "P3"),
    }
    return inventory


def render_md(inv: dict) -> str:
    cov = inv["spec_coverage"]
    lines = [
        "# OpenFocus UI audit (generated)",
        "",
        f"Source root: `{inv['root']}` — {inv['files_scanned']} Python files scanned with AST (read-only).",
        "Regenerate: `python tools/audit_openfocus.py <OpenFocus checkout>`",
        "",
        "## QtWidgets usage by priority",
        "",
        "| Class | Priority | Count | First sites |",
        "| --- | --- | --- | --- |",
    ]
    for row in inv["qt_widgets"]:
        lines.append(f"| `{row['class']}` | {row['priority']} | {row['count']} | {', '.join(row['sites'][:3])} |")
    lines += [
        "",
        "## SPEC coverage",
        "",
        f"- P0 found ({len(cov['P0']['found'])}): {', '.join('`'+c+'`' for c in cov['P0']['found'])}",
        f"- P0 absent ({len(cov['P0']['absent'])}): {', '.join('`'+c+'`' for c in cov['P0']['absent'])}",
        f"- P1 found ({len(cov['P1']['found'])}): {', '.join('`'+c+'`' for c in cov['P1']['found'])}",
        f"- P1 absent ({len(cov['P1']['absent'])}): {', '.join('`'+c+'`' for c in cov['P1']['absent'])}",
        f"- P2 found ({len(cov['P2']['found'])}): {', '.join('`'+c+'`' for c in cov['P2']['found'])}",
        f"- Used but unbucketed (needs a migration decision): {', '.join('`'+c+'`' for c in cov['unbucketed_used'])}",
        "",
        "## Custom QWidget subclasses",
        "",
        "| Class | Bases | Where |",
        "| --- | --- | --- |",
    ]
    for row in inv["custom_widgets"]:
        lines.append(f"| `{row['class']}` | {', '.join(row['bases'])} | {row['where']} |")
    lines += [
        "",
        "## objectName / dynamic property conventions (openfocus ctl surface)",
        "",
        f"- `setObjectName` values ({len(inv['object_names'])}): "
        + ", ".join(f"`{k}`×{v}" for k, v in list(inv["object_names"].items())[:40]),
        f"- `setProperty` keys: {', '.join(f'`{k}`×{v}' for k, v in inv['dynamic_properties'].items())}",
        f"- `controlId` appears in: {', '.join(inv['control_id_sites'][:20])}",
        "",
        "## QSS selectors seen in style strings",
        "",
        ", ".join(f"`{k}`" for k in list(inv["qss_selectors"])[:60]),
        "",
        "## Locales",
        "",
        ", ".join(inv["locales"]),
        "",
        "Migration rule (SPEC Milestone 4): Liquid* replacements must keep the Qt base",
        "class, `objectName`, `controlId` property, and signal names so `openfocus ctl`",
        "keeps working unchanged.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="OpenFocus checkout root")
    ap.add_argument("--out", default="docs", help="output directory (default: docs)")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not (root / "main.py").exists():
        print(f"warning: {root} has no main.py; is this the OpenFocus root?", file=sys.stderr)
    inv = scan(root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "openfocus_widget_inventory.json").write_text(
        json.dumps(inv, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out / "OPENFOCUS_AUDIT.md").write_text(render_md(inv), encoding="utf-8")
    print(f"scanned {inv['files_scanned']} files, {len(inv['qt_widgets'])} QtWidgets classes, "
          f"{len(inv['custom_widgets'])} custom widgets -> {out}/OPENFOCUS_AUDIT.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
