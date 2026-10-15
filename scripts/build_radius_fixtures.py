from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[1] / "examples"


def pdf(path, lines):
    with pymupdf.open() as d:
        p = d.new_page()
        p.insert_text((50, 60), "\n".join(lines), fontsize=11)
        d.save(path)


if __name__ == "__main__":
    pdf(
        ROOT / "synthetic_radius.pdf",
        [
            "SYNTHETIC RADIUS REPORT - NOT A REAL PROPERTY",
            "Database | 0-1/8 mile | 1/8-1/4 mile",
            "UST | 0 | 2",
            "LUST | 1 | 0",
            "No unique property totals or classifications are asserted.",
        ],
    )
    pdf(
        ROOT / "synthetic_radius_missing.pdf",
        ["SYNTHETIC NEGATIVE FIXTURE", "No count-table evidence is present."],
    )
    pdf(
        ROOT / "synthetic_radius_incomplete.pdf",
        [
            "SYNTHETIC INCOMPLETE COUNTS",
            "Database | 0-1/8 mile | 1/8-1/4 mile",
            "UST | ? | 2",
            "LUST | 1 | 0",
        ],
    )
    pdf(
        ROOT / "synthetic_radius_conflict.pdf",
        [
            "SYNTHETIC CONFLICTING VALUES",
            "Database | 0-1/8 mile | 1/8-1/4 mile",
            "UST | 9 | 2",
            "LUST | 1 | 0",
        ],
    )
    with pymupdf.open() as d:
        d.new_page()
        d.save(ROOT / "synthetic_radius_scanned.pdf")
