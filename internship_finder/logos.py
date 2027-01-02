"""Logos for the chart of the companies you watch.

The ones in data/logos come from two free collections (data/logos/SOURCES.md). For another company, put a picture named
after it, such as ramp.png, into a folder of your own and name that folder in config.toml ([watch] logos).
"""

import base64
from pathlib import Path

from .normalize import company_key

OURS = Path(__file__).resolve().parent / "data" / "logos"
KINDS = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}


def find(company, folder=None):
    """The company's logo as an address that holds the whole picture, or "" if there is none."""
    name = company_key(company)
    for place in (folder, OURS) if name else ():
        for ending, kind in KINDS.items():
            if place and (path := Path(place) / f"{name}{ending}").is_file():
                return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"
    return ""
