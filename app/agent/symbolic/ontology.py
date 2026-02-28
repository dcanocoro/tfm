"""Compatibility shim for legacy imports.

New code should import from `app.agent.symbolic.knowledge_model`.
"""

from .knowledge_model import *  # noqa: F401,F403
from .namespaces import EX, FIN, USER

