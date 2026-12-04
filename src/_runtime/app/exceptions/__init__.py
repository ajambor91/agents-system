"""Runtime errors; defined in lib.runtime, re-exported for the runtime package."""

from lib.runtime import RuntimeDispatchError, RuntimeProtocolError

__all__ = ['RuntimeProtocolError', 'RuntimeDispatchError']
