"""Restricted globals for `input_mapping` / `output_mapping` in ``PlanExecutor``.

`get_mapping_exec_globals` is the only definition of which names are available;
``format_mapping_sandbox_for_prompt`` derives the model-facing list from the same
data so the prompt and runtime never drift.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any


def get_mapping_exec_globals() -> dict[str, Any]:
    """Namespace passed as *globals* to :func:`exec` when compiling mapping functions.

    Mapping code must not rely on any name that is not included here. ``__builtins__``
    is a minimal dict of safe callables; modules and a few type constructors are
    top-level keys so the model and docs can name them directly.
    """
    return {
        "__builtins__": {
            "int": int,
            "float": float,
            "str": str,
            "bool": bool,
            "len": len,
            "abs": abs,
            "min": min,
            "max": max,
            "round": round,
            "sum": sum,
            "all": all,
            "any": any,
            "ord": ord,
            "chr": chr,
            "divmod": divmod,
            "pow": pow,
            "ValueError": ValueError,
            "TypeError": TypeError,
            "KeyError": KeyError,
            "IndexError": IndexError,
            "RuntimeError": RuntimeError,
        },
        "re": re,
        "json": json,
        "math": math,
        "isinstance": isinstance,
        "dict": dict,
        "list": list,
        "tuple": tuple,
        "set": set,
        "range": range,
        "enumerate": enumerate,
        "zip": zip,
        "sorted": sorted,
        "reversed": reversed,
    }


def format_mapping_sandbox_for_prompt() -> str:
    """Whitelisted global names for the tool-mapper LLM prompt (no negative list)."""
    g = get_mapping_exec_globals()
    blt = g["__builtins__"]
    if not isinstance(blt, dict):
        return ""
    builtin_list = [f"`{n}`" for n in sorted(blt)]
    top = [f"`{k}`" for k in sorted(k for k in g if k != "__builtins__")]
    return (
        "Mapping code is executed with a **fixed** global namespace: only the symbols below are "
        "defined, in addition to the mapping function's parameters, local names, and literals.\n"
        "\n"
        f"- **Modules and helpers:** {', '.join(top)}\n"
        f"- **Callables and exceptions (used like built-ins):** {', '.join(builtin_list)}"
    )
