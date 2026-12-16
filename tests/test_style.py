"""The interface stays plain: no Material icons or emoji in page code, navigation or messages."""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "app.py", *sorted((ROOT / "app_pages").glob("*.py")), *sorted((ROOT / "agroclimatic").rglob("*.py"))]
# Pictographic ranges: misc symbols & dingbats, emoji blocks, variation selector 16.
EMOJI = re.compile("[☀-➿\U0001f000-\U0001faff️]")


def test_no_material_icons_or_emoji_in_the_interface():
    found = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), 1):
            if ":material/" in line or EMOJI.search(line):
                found.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not found, "\n".join(found)
