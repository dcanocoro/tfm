import pkgutil
import importlib
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

def load_workflows():
    """
    Importa dinámicamente todos los módulos en la carpeta 'definitions'.
    Esto dispara los decoradores @register_workflow.
    """
    from . import definitions
    
    package_path = definitions.__path__
    prefix = definitions.__name__ + "."

    for _, name, _ in pkgutil.iter_modules(package_path, prefix):
        try:
            importlib.import_module(name)
            logger.info(f"Loaded workflow module: {name}")
        except Exception as e:
            logger.error(f"Failed to load workflow module {name}: {e}")

load_workflows()