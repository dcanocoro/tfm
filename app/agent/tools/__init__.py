from typing import Protocol, Any, Dict, Callable

# Simple Tool Protocol
# A tool is just a callable that returns a string (or something convertible to string)
class Tool(Protocol):
    name: str
    description: str
    func: Callable[..., Any]
    
    def __call__(self, *args, **kwargs) -> Any:
        ...
