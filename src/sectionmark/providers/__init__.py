from sectionmark.config import Settings
from sectionmark.providers.base import (
    Provider,
    ProviderDown,
    ProviderError,
    Reply,
    Results,
    ToolCall,
    ToolOutput,
    User,
)

__all__ = ["Provider", "ProviderDown", "ProviderError", "Reply", "Results", "ToolCall",
           "ToolOutput", "User", "make_provider"]


def make_provider(settings: Settings) -> Provider:
    if settings.provider == "claude":
        from sectionmark.providers.claude import ClaudeProvider

        return ClaudeProvider(settings.claude_model)
    if settings.provider == "ollama":
        from sectionmark.providers.ollama import OllamaProvider

        return OllamaProvider(settings.ollama_model, settings.ollama_url,
                              settings.ollama_context)
    raise ValueError("SECTIONMARK_PROVIDER must be ollama or claude")
