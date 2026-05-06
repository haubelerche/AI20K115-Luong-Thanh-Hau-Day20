"""Namespace shim to make `python -m multi_agent_research_lab...` work without installation."""

from pathlib import Path
from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)  # type: ignore[name-defined]
SRC_PACKAGE = Path(__file__).resolve().parent.parent / "src" / "multi_agent_research_lab"
if SRC_PACKAGE.exists():
    __path__.append(str(SRC_PACKAGE))
