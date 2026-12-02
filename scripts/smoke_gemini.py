"""Live Gemini smoke test for pull requests.

The unit tests replace google-genai with a fake, so they cannot catch an SDK or model
change that breaks the real request (e.g. the google-genai 3.0 default switch to the v1
API, which 404'd every daily run). This makes one tiny request per configured model,
with the same client and JSON-schema config the pipeline uses, and fails loudly.
"""
import json
import sys

from google.genai import __version__ as sdk_version

from gemini_client import API_VERSION, json_config, make_client, model_names

SCHEMA = {
    'type': 'object',
    'properties': {'status': {'type': 'string'}},
    'required': ['status'],
}


def main():
    try:
        client = make_client()
        models = model_names()
    except ValueError as error:
        sys.exit(f'❌ {error}. Dependabot PRs read Dependabot secrets: add GEMINI_API_KEY under '
                 'Settings → Secrets and variables → Dependabot as well.')
    print(f'google-genai {sdk_version}, API {API_VERSION}, models {models}')
    failed = []
    for model in models:
        try:
            response = client.models.generate_content(
                model=model, contents='Reply with {"status": "ok"}.', config=json_config(SCHEMA))
            data = json.loads(response.text or '')
            if data.get('status') != 'ok':
                raise ValueError(f'unexpected payload: {data!r}')
            print(f'✅ {model} (served by {getattr(response, "model_version", "?")})')
        except Exception as error:
            print(f'❌ {model}: {error}')
            failed.append(model)
    if failed:
        sys.exit(f'Smoke test failed for: {", ".join(failed)}')


if __name__ == '__main__':
    main()
