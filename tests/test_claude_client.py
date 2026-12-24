"""Claude provider: the adapter must look like the google-genai client to quality_pipeline."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[1] / 'scripts'))


class _APIStatusError(Exception):
    def __init__(self, message, status_code=None, type=None):
        super().__init__(message)
        self.status_code = status_code
        self.type = type


class _RateLimitError(_APIStatusError):
    pass


class _APIConnectionError(Exception):
    pass


fake_anthropic = types.ModuleType('anthropic')
fake_anthropic.Anthropic = lambda **kwargs: kwargs
fake_anthropic.WorkloadIdentityCredentials = lambda **kwargs: ('wif', kwargs)
fake_anthropic.APIStatusError = _APIStatusError
fake_anthropic.RateLimitError = _RateLimitError
fake_anthropic.APIConnectionError = _APIConnectionError
sys.modules['anthropic'] = fake_anthropic

import claude_client  # noqa: E402
import llm_client  # noqa: E402


class _Stream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


def _message(text, stop_reason='end_turn'):
    usage = types.SimpleNamespace(model_dump=lambda mode='json': {'input_tokens': 10, 'output_tokens': 5})
    content = [types.SimpleNamespace(type='thinking', thinking=''), types.SimpleNamespace(type='text', text=text)]
    return types.SimpleNamespace(stop_reason=stop_reason, content=content, model='claude-opus-5-6', usage=usage)


def _client(result):
    calls = []

    def stream(**kwargs):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return _Stream(result)

    sdk = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream)))
    return claude_client.ClaudeClient(sdk, effort='medium'), calls


def test_claude_adapter_sends_schema_and_returns_genai_shape():
    schema = {'type': 'object', 'properties': {'status': {'type': 'string'}}, 'required': ['status'],
              'additionalProperties': False}
    client, calls = _client(_message('{"status": "ok"}'))
    response = client.models.generate_content(model='claude-opus-5-6', contents='hi', config=claude_client.json_config(schema))
    assert json.loads(response.text) == {'status': 'ok'}
    assert response.model_version == 'claude-opus-5-6'
    assert response.usage_metadata.model_dump(mode='json')['output_tokens'] == 5
    sent = calls[0]
    assert sent['output_config'] == {'effort': 'medium', 'format': {'type': 'json_schema', 'schema': schema}}
    assert sent['fallbacks'] == 'default' and sent['betas'] == [claude_client.FALLBACK_BETA]
    assert 'temperature' not in sent and 'thinking' not in sent


def test_claude_adapter_discards_schema_failures_and_stops_on_truncation():
    client, _ = _client(_message('{"stat', stop_reason='schema_enforcement_failed'))
    assert client.models.generate_content(model='m', contents='x', config={'schema': {}}).text == ''
    client, _ = _client(_message('{"stat', stop_reason='max_tokens'))
    with pytest.raises(claude_client.ClaudeError, match='max_tokens'):
        client.models.generate_content(model='m', contents='x', config={'schema': {}})


@pytest.mark.parametrize('error, code', [
    (_RateLimitError('slow down', 429), 429),
    (_APIStatusError('busy', 529, 'overloaded_error'), 503),
    (_APIStatusError('no such model', 404, 'not_found_error'), 404),
    (_APIConnectionError('reset'), 503),
])
def test_claude_errors_carry_codes_the_pipeline_retries_on(error, code):
    client, _ = _client(error)
    with pytest.raises(claude_client.ClaudeError) as raised:
        client.models.generate_content(model='m', contents='x', config={'schema': {}})
    assert raised.value.code == code


def test_provider_switch(monkeypatch):
    monkeypatch.delenv('AI_PROVIDER', raising=False)
    assert llm_client.provider() == 'gemini'
    monkeypatch.setenv('AI_PROVIDER', 'Claude')
    monkeypatch.setenv('CLAUDE_MODEL_NAMES', 'claude-opus-5-6, claude-sonnet-5-6')
    assert llm_client.model_names() == ['claude-opus-5-6', 'claude-sonnet-5-6']
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    with pytest.raises(ValueError, match='AI_PROVIDER'):
        llm_client.provider()


def test_quality_report_runs_end_to_end_on_claude(monkeypatch):
    """The plan/draft/review stages need nothing Gemini-specific from the client."""
    import quality_pipeline
    from test_pipeline import quality_fixture
    items, plan, report = quality_fixture()
    review = {'verified': True, 'findings': [], 'removed_entries': [], 'report': report}
    replies = iter([plan, report, review])

    def stream(**kwargs):
        return _Stream(_message(json.dumps(next(replies))))

    sdk = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream)))
    monkeypatch.setenv('AI_PROVIDER', 'claude')
    result = quality_pipeline.generate_quality_report(items, 'daily', client=claude_client.ClaudeClient(sdk))
    assert result['section_devtools'] == report['section_devtools']


FEDERATION_ENV = ('ANTHROPIC_API_KEY', 'ANTHROPIC_FEDERATION_RULE_ID', 'ANTHROPIC_ORGANIZATION_ID',
                  'ANTHROPIC_SERVICE_ACCOUNT_ID', 'ANTHROPIC_WORKSPACE_ID',
                  'ACTIONS_ID_TOKEN_REQUEST_URL', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN')


def _clear_credentials(monkeypatch):
    for name in FEDERATION_ENV:
        monkeypatch.delenv(name, raising=False)


def test_api_key_wins_when_set(monkeypatch):
    _clear_credentials(monkeypatch)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-test')
    monkeypatch.setenv('ANTHROPIC_FEDERATION_RULE_ID', 'fdrl_1')
    assert claude_client.make_client()._client == {'api_key': 'sk-test'}


def test_github_actions_uses_workload_identity_without_a_key(monkeypatch):
    _clear_credentials(monkeypatch)
    monkeypatch.setenv('ANTHROPIC_FEDERATION_RULE_ID', 'fdrl_1')
    monkeypatch.setenv('ANTHROPIC_ORGANIZATION_ID', '00000000-0000-0000-0000-000000000000')
    monkeypatch.setenv('ANTHROPIC_WORKSPACE_ID', 'wrkspc_1')
    monkeypatch.setenv('ACTIONS_ID_TOKEN_REQUEST_URL', 'https://gha.example/token?api-version=2.0')
    monkeypatch.setenv('ACTIONS_ID_TOKEN_REQUEST_TOKEN', 'req-token')
    kind, credentials = claude_client.make_client()._client['credentials']
    assert kind == 'wif'
    assert credentials['federation_rule_id'] == 'fdrl_1'
    assert credentials['workspace_id'] == 'wrkspc_1' and credentials['service_account_id'] is None
    assert credentials['identity_token_provider'] is claude_client.github_oidc_token
    monkeypatch.delenv('ANTHROPIC_ORGANIZATION_ID')
    with pytest.raises(ValueError, match='ANTHROPIC_ORGANIZATION_ID'):
        claude_client.make_client()


def test_github_oidc_token_requests_the_anthropic_audience_each_time(monkeypatch):
    import io
    import json as _json
    seen = []

    def urlopen(request, timeout):
        seen.append((request.full_url, request.get_header('Authorization')))
        return io.BytesIO(_json.dumps({'value': f'jwt-{len(seen)}'}).encode())

    monkeypatch.setattr(claude_client.urllib.request, 'urlopen', urlopen)
    monkeypatch.setenv('ACTIONS_ID_TOKEN_REQUEST_URL', 'https://gha.example/token?api-version=2.0')
    monkeypatch.setenv('ACTIONS_ID_TOKEN_REQUEST_TOKEN', 'req-token')
    assert claude_client.github_oidc_token() == 'jwt-1'
    assert claude_client.github_oidc_token() == 'jwt-2'
    url, auth = seen[0]
    assert url == 'https://gha.example/token?api-version=2.0&audience=https%3A%2F%2Fapi.anthropic.com'
    assert auth == 'Bearer req-token'
    monkeypatch.delenv('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
    with pytest.raises(ValueError, match='id-token: write'):
        claude_client.github_oidc_token()


def test_without_key_or_actions_falls_back_to_sdk_lookup(monkeypatch):
    _clear_credentials(monkeypatch)
    assert claude_client.make_client()._client == {}


def test_prompt_parts_cache_the_shared_prefix():
    client, calls = _client(_message('{"status": "ok"}'))
    schema = {'type': 'object', 'properties': {}, 'additionalProperties': False}
    client.models.generate_content(model='m', contents=['instructions and sources', 'stage text'], config={'schema': schema})
    blocks = calls[0]['messages'][0]['content']
    assert blocks[0] == {'type': 'text', 'text': 'instructions and sources', 'cache_control': {'type': 'ephemeral'}}
    assert blocks[1] == {'type': 'text', 'text': 'stage text'}
    client.models.generate_content(model='m', contents='one prompt', config={'schema': schema})
    assert calls[1]['messages'][0]['content'] == [{'type': 'text', 'text': 'one prompt'}]

def test_empty_repository_variables_fall_back_to_defaults(monkeypatch):
    # GitHub passes an unset `vars.X` to the job as an empty string.
    monkeypatch.setenv('CLAUDE_MODEL_NAMES', '')
    monkeypatch.setenv('CLAUDE_EFFORT', '')
    assert claude_client.model_names() == [claude_client.DEFAULT_MODELS]
    client, _ = _client(_message('{}'))
    assert claude_client.ClaudeClient(object()).effort == claude_client.DEFAULT_EFFORT
