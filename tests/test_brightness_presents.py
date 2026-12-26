#!/usr/bin/env python3
"""Every engine frame gets the brightness immediately before it is presented."""
from pathlib import Path
import re

source = Path(__file__).resolve().parents[1] / "source"
files = [p for folder in ("src", "first_party/tig/src") for p in sorted((source / folder).rglob("*"))
         if p.suffix in (".c", ".inc", ".h")]
presents = 0
gains = 0
for path in files:
    lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    gains += sum(line.startswith("tig_video_apply_gamma(") for line in lines)
    for index, line in enumerate(lines):
        match = re.search(r"\bSDL_RenderPresent\s*\(([^()]*)\)", line)
        if match is None or line.startswith(("//", "*")):
            continue
        presents += 1
        want = f"tig_video_apply_gamma({match[1]});"
        assert lines[index - 1] == want, f"{path.relative_to(source)}: `{line}` needs `{want}` right before it"
assert presents == 5, f"{presents} presents found: check that the new one shows the brightness"
assert gains == presents, f"{gains} brightness calls for {presents} presents"
print("Brightness is applied before every present")
