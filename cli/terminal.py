from __future__ import annotations

import os
import sys
from typing import Literal, TextIO

from rich.console import Console

ColorMode = Literal["auto", "always", "never"]


def rich_console(*, color_mode: ColorMode, file: TextIO) -> Console:
    """Rich Console honoring --color and NO_COLOR."""
    if color_mode == "never":
        return Console(file=file, force_terminal=False, no_color=True, soft_wrap=True)
    if color_mode == "always":
        return Console(file=file, force_terminal=True, soft_wrap=True)
    no_color = os.environ.get("NO_COLOR") is not None
    return Console(file=file, no_color=no_color, soft_wrap=True)
