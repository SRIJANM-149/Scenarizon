"""Bad: exits 1."""
import sys

for i in range(80):
    print(f"line {i}", file=sys.stderr)
sys.exit(1)
