"""Claude (Anthropic API) client that the pipeline can use in place of Gemini.

The pipeline talks to a client shaped like google-genai's: `client.models.generate_content(
model=..., contents=..., config=...)` returning an object with `.text`, `.model_version` and
`.usage_metadata`. `ClaudeClient` gives the Anthropic Messages API that same shape, so the
plan/draft/review stages and their validation stay provider-neutral.
"""
import os

import anthropic

# Comma-separated CLAUDE_MODEL_NAMES overrides this; later names are fallbacks on 400/404.
DEFAULT_MODELS = 'claude-opus-5-6'
# low | medium | high | xhigh | max. Claude Opus 5.6 defaults to medium, so set it explicitly.
DEFAULT_EFFORT = 'medium'
# Streaming keeps long weekly plans (70+ sources) clear of HTTP timeouts.
MAX_TOKENS = 64000
# On a safety refusal the API re-runs the request on a fallback model it picks by category.
FALLBACK_BETA = 'server-side-fallback-2026-07-01'


class ClaudeError(Exception):
    """Carries an HTTP-like `code`, which quality_pipeline uses to retry (429/503) or fall back (400/404)."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class _Usage:
    def __init__(self, usage):
        self._usage = usage

    def model_dump(self, mode='json'):
        return self._usage.model_dump(mode=mode)


class _Response:
    def __init__(self, text, model_version, usage):
        self.text = text
        self.model_version = model_version
        self.usage_metadata = _Usage(usage) if usage is not None else None


def model_names():
    names = [name.strip() for name in os.getenv('CLAUDE_MODEL_NAMES', DEFAULT_MODELS).split(',') if name.strip()]
    if not names:
        raise ValueError('CLAUDE_MODEL_NAMES contains no valid model names')
    return names


def make_client(api_key=None):
    key = api_key or os.getenv('ANTHROPIC_API_KEY')
    if not key:
        raise ValueError('ANTHROPIC_API_KEY is not set')
    return ClaudeClient(anthropic.Anthropic(api_key=key))


def json_config(schema=None):
    return {'schema': schema}


class ClaudeClient:
    def __init__(self, client, effort=None):
        self._client = client
        self.effort = effort or os.getenv('CLAUDE_EFFORT', DEFAULT_EFFORT)
        self.models = self

    def generate_content(self, model, contents, config=None):
        schema = (config or {}).get('schema')
        output_config = {'effort': self.effort}
        if schema:
            output_config['format'] = {'type': 'json_schema', 'schema': schema}
        else:
            contents += '\n\nReturn a single JSON value and nothing else.'
        try:
            with self._client.beta.messages.stream(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks='default',
                output_config=output_config,
                messages=[{'role': 'user', 'content': contents}],
            ) as stream:
                message = stream.get_final_message()
        except anthropic.RateLimitError as error:
            raise ClaudeError(str(error), 429) from error
        except anthropic.APIStatusError as error:
            # A stream error event arrives with status 200; an overload is worth one more try.
            overloaded = getattr(error, 'type', None) == 'overloaded_error' or error.status_code in (500, 529)
            raise ClaudeError(str(error), 503 if overloaded else error.status_code) from error
        except anthropic.APIConnectionError as error:
            raise ClaudeError(str(error), 503) from error

        if message.stop_reason == 'schema_enforcement_failed':
            # Discard the output; an empty text fails JSON parsing and the pipeline asks again.
            return _Response('', message.model, message.usage)
        if message.stop_reason != 'end_turn':
            raise ClaudeError(f'{model} stopped with {message.stop_reason}', None)
        text = next((block.text for block in reversed(message.content) if block.type == 'text'), '')
        return _Response(text, message.model, message.usage)
