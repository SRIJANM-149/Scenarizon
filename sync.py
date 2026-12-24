"""Copy the shared modules from horizon-scenarios into the mentor and student packages.

Edit shared code only in horizon-scenarios, then run `python sync.py`. `python sync.py --check` changes nothing and
exits 1 if a copy differs.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE = ROOT / "horizon-scenarios" / "src" / "horizon_scenarios"
# The student list is short on purpose: nothing about how hidden scenarios are made, and no reference backtester.
COPIES = {
    ROOT / "horizon-mentor" / "src" / "horizon_mentor": sorted(f.name for f in SOURCE.glob("*.py")),
    ROOT / "horizon-student" / "src" / "horizon_student": [
        "contract1.py", "constraints.py", "execute.py", "lookahead.py", "manifest.py", "scenario.py"],
}


def main() -> int:
    check = "--check" in sys.argv[1:]
    different = [(SOURCE / name, folder / name) for folder, names in COPIES.items() for name in names
                 if not (folder / name).exists() or (folder / name).read_bytes() != (SOURCE / name).read_bytes()]
    for source, copy in different:
        print("differs:" if check else "updated:", copy.relative_to(ROOT))
        if not check:
            copy.write_bytes(source.read_bytes())
    return 1 if check and different else 0


if __name__ == "__main__":
    sys.exit(main())
