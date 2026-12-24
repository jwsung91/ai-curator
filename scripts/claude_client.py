"""Claude (Anthropic API) client that the pipeline can use in place of Gemini.

The pipeline talks to a client shaped like google-genai's: `client.models.generate_content(
model=..., contents=..., config=...)` returning an object with `.text`, `.model_version` and
`.usage_metadata`. `ClaudeClient` gives the Anthropic Messages API that same shape, so the
plan/draft/review stages and their validation stay provider-neutral.
"""
import json
import os
import urllib.parse
import urllib.request

import anthropic

# Comma-separated CLAUDE_MODEL_NAMES overrides this; later names are fallbacks on 400/404.
DEFAULT_MODELS = 'claude-opus-5-6'
# low | medium | high | xhigh | max. Claude Opus 5.6 defaults to medium, so set it explicitly.
DEFAULT_EFFORT = 'medium'
# Streaming keeps long weekly plans (70+ sources) clear of HTTP timeouts.
MAX_TOKENS = 64000
# On a safety refusal the API re-runs the request on a fallback model it picks by category.
FALLBACK_BETA = 'server-side-fallback-2026-07-01'
# Audience the Console's GitHub Actions federation rule expects.
OIDC_AUDIENCE = 'https://api.anthropic.com'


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
    # An unset repository variable reaches the workflow env as '', not as a missing key.
    configured = os.getenv('CLAUDE_MODEL_NAMES', '').strip() or DEFAULT_MODELS
    names = [name.strip() for name in configured.split(',') if name.strip()]
    if not names:
        raise ValueError('CLAUDE_MODEL_NAMES contains no valid model names')
    return names


def make_client(api_key=None):
    """Pick a credential without storing a secret in CI.

    1. An explicit key or ANTHROPIC_API_KEY (local runs, or if you ever prefer a key).
    2. GitHub Actions with ANTHROPIC_FEDERATION_RULE_ID set: Workload Identity Federation.
       Each token exchange fetches a fresh GitHub OIDC token, because GitHub's tokens
       expire after about 5 minutes and Anthropic accepts each one only once.
    3. Otherwise the SDK's own lookup: a federation token file or an `ant auth login`
       sign-in on your own computer.
    """
    key = api_key or os.getenv('ANTHROPIC_API_KEY')
    if key:
        return ClaudeClient(anthropic.Anthropic(api_key=key))
    if os.getenv('ANTHROPIC_FEDERATION_RULE_ID') and os.getenv('ACTIONS_ID_TOKEN_REQUEST_URL'):
        organization_id = os.getenv('ANTHROPIC_ORGANIZATION_ID')
        if not organization_id:
            raise ValueError('ANTHROPIC_ORGANIZATION_ID is not set')
        credentials = anthropic.WorkloadIdentityCredentials(
            identity_token_provider=github_oidc_token,
            federation_rule_id=os.environ['ANTHROPIC_FEDERATION_RULE_ID'],
            organization_id=organization_id,
            service_account_id=os.getenv('ANTHROPIC_SERVICE_ACCOUNT_ID') or None,
            workspace_id=os.getenv('ANTHROPIC_WORKSPACE_ID') or None,
        )
        return ClaudeClient(anthropic.Anthropic(credentials=credentials))
    return ClaudeClient(anthropic.Anthropic())


def github_oidc_token():
    """A fresh GitHub Actions OIDC token for the Anthropic audience (needs `id-token: write`)."""
    url = os.getenv('ACTIONS_ID_TOKEN_REQUEST_URL')
    request_token = os.getenv('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
    if not url or not request_token:
        raise ValueError('GitHub OIDC token is unavailable: give the job `permissions: id-token: write`')
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parts.query) + [('audience', OIDC_AUDIENCE)]
    request = urllib.request.Request(
        urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query))),
        headers={'Authorization': f'Bearer {request_token}'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)['value']


def json_config(schema=None):
    return {'schema': schema}


def content_blocks(contents):
    """A prompt string, or a list of parts, as text blocks.

    With more than one part, the first part (the instructions and sources that the plan and
    review stages share) gets a cache breakpoint, so the second stage reads it from cache.
    """
    parts = [contents] if isinstance(contents, str) else [part for part in contents if part]
    blocks = [{'type': 'text', 'text': part} for part in parts]
    if len(blocks) > 1:
        blocks[0]['cache_control'] = {'type': 'ephemeral'}
    return blocks


class ClaudeClient:
    # quality_pipeline sends prompts as parts to clients that set this, so the shared prefix can be cached.
    accepts_parts = True

    def __init__(self, client, effort=None):
        self._client = client
        self.effort = effort or os.getenv('CLAUDE_EFFORT', '').strip() or DEFAULT_EFFORT
        self.models = self

    def generate_content(self, model, contents, config=None):
        schema = (config or {}).get('schema')
        output_config = {'effort': self.effort}
        if schema:
            output_config['format'] = {'type': 'json_schema', 'schema': schema}
        blocks = content_blocks(contents)
        if not schema:
            blocks.append({'type': 'text', 'text': 'Return a single JSON value and nothing else.'})
        try:
            with self._client.beta.messages.stream(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks='default',
                output_config=output_config,
                messages=[{'role': 'user', 'content': blocks}],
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
