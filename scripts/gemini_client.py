"""Gemini client settings shared by the pipeline, evaluation scripts and the smoke test.

Keep every setting that decides *which* endpoint and model we hit in this one module,
so the PR smoke test exercises exactly what the scheduled pipeline will use.
"""
import os

from google import genai
from google.genai import types

# google-genai 3.0 changed its default from v1beta to v1. Pin it explicitly so an SDK
# upgrade can never silently move us to a different API surface.
API_VERSION = 'v1beta'
# A concrete model rather than a moving alias such as gemini-flash-latest. Comma-separated
# GEMINI_MODEL_NAMES overrides this; later names are fallbacks on 400/404.
DEFAULT_MODELS = 'gemini-3.8-flash'
TIMEOUT_MS = 180000


def model_names():
    names = [name.strip() for name in (os.getenv('GEMINI_MODEL_NAMES') or DEFAULT_MODELS).split(',') if name.strip()]
    if not names:
        raise ValueError('GEMINI_MODEL_NAMES contains no valid model names')
    return names


def make_client(api_key=None):
    key = api_key or os.getenv('GEMINI_API_KEY')
    if not key:
        raise ValueError('GEMINI_API_KEY is not set')
    return genai.Client(api_key=key, http_options=types.HttpOptions(api_version=API_VERSION, timeout=TIMEOUT_MS))


def json_config(schema=None):
    return types.GenerateContentConfig(response_mime_type='application/json', temperature=0.2,
                                       **({'response_json_schema': schema} if schema else {}))
