"""Tool package: registry + the M1 tool set."""

from __future__ import annotations

from pathlib import Path

from .registry import ToolRegistry, ToolSpec
from .doc_tool import SPEC as DOC_SPEC
from .exec_tool import SPEC as EXEC_SPEC
from .files_tool import SPEC as FILES_SPEC
from .sympy_tool import SPEC as SYMPY_SPEC
from .unit_tool import SPEC as UNIT_SPEC


def build_default_registry(
    workspace: Path,
    rag_tool: ToolSpec | None = None,
    extra_tools: list[ToolSpec] | None = None,
) -> ToolRegistry:
    registry = ToolRegistry(context={"_workspace": str(workspace)})
    for spec in (SYMPY_SPEC, UNIT_SPEC, EXEC_SPEC, FILES_SPEC, DOC_SPEC):
        registry.register(spec)
    if rag_tool is not None:
        registry.register(rag_tool)
    for spec in extra_tools or []:
        registry.register(spec)
    return registry


__all__ = ["ToolRegistry", "ToolSpec", "build_default_registry"]
