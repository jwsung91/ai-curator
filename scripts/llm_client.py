"""Pick the model provider for the report pipeline: AI_PROVIDER=gemini (default) or claude.

Both provider modules expose make_client(), model_names() and json_config(), and their clients
answer `client.models.generate_content(model=..., contents=..., config=...)`.
"""
import os

PROVIDERS = ('gemini', 'claude')


def provider():
    name = os.getenv('AI_PROVIDER', 'gemini').strip().lower() or 'gemini'
    if name not in PROVIDERS:
        raise ValueError(f'AI_PROVIDER must be one of {", ".join(PROVIDERS)} (got {name!r})')
    return name


def _module():
    if provider() == 'claude':
        import claude_client
        return claude_client
    import gemini_client
    return gemini_client


def make_client(api_key=None):
    return _module().make_client(api_key)


def model_names():
    return _module().model_names()


def json_config(schema=None):
    return _module().json_config(schema)
