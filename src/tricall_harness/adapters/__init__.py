"""Optional model/provider adapters (stdlib only)."""
from .openai_compatible import ModelCompletion, OpenAICompatibleChatModel

__all__ = ["ModelCompletion", "OpenAICompatibleChatModel"]
