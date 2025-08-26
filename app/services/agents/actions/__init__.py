import importlib
import pkgutil
import logging

logger = logging.getLogger(__name__)

_LOADED = False  # prevent double-loading under hot reloaders

def load_all_actions() -> None:
    """
    Import every module in this package whose filename starts with 'action_'.
    Each action module should self-register its verbs/objects when imported.
    """
    global _LOADED
    if _LOADED:
        return

    pkg_name = __name__
    for m in pkgutil.iter_modules(__path__):  # __path__ is provided by Python for packages
        if m.name.startswith("action_"):
            importlib.import_module(f"{pkg_name}.{m.name}")
            logger.info("Loaded action module: %s.%s", pkg_name, m.name)
    _LOADED = True