"""Claude API calls for tasks: one by one (eval, sample) or through the Message Batches API (batch, 50% cheaper).

Every call uses structured output (output_config.format = the task's output_schema.json), so the reply is JSON.
"""
import json
import logging
import time
from collections.abc import Iterator

import anthropic

from ai.core.task import Task
from src import config  # noqa: F401  (loads .env so the SDK finds ANTHROPIC_API_KEY)

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    """Returns one shared Anthropic client (created on first use)."""
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def request_params(task: Task, user_message: str) -> dict:
    """Builds the request for one input row: model, cached system prompt, user message, effort, JSON schema."""
    return {
        'model': task.model,
        'max_tokens': task.max_tokens,
        'system': [{'type': 'text', 'text': task.system_prompt, 'cache_control': {'type': 'ephemeral'}}],
        'messages': [{'role': 'user', 'content': user_message}],
        'output_config': {
            'effort': task.effort,
            'format': {'type': 'json_schema', 'schema': task.output_schema},
        },
    }


def parse_message(message) -> tuple[dict | None, str | None]:
    """Turns a Claude reply into (output, None), or (None, error) for a refusal, a cut-off reply or bad JSON."""
    if message.stop_reason == 'refusal':
        return None, f'refusal ({getattr(message.stop_details, "category", None)})'
    if message.stop_reason == 'max_tokens':
        return None, 'max_tokens reached: raise max_tokens in task.yaml'
    text = next((b.text for b in message.content if b.type == 'text'), None)
    try:
        return json.loads(text), None
    except (TypeError, json.JSONDecodeError) as e:
        return None, f'no valid JSON in reply: {e}'


def call_sync(task: Task, user_message: str) -> tuple[dict | None, str | None]:
    """Calls Claude once and waits for the reply. Returns (output, None) or (None, error); never raises on API errors."""
    try:
        message = client().messages.create(**request_params(task, user_message))
    except anthropic.APIStatusError as e:    # 429 / 5xx were already retried by the SDK
        return None, f'API error {e.status_code}: {e.message}'
    except anthropic.APIConnectionError:
        return None, 'connection error'
    return parse_message(message)


def submit_batch(task: Task, items: list[tuple[str, str]]) -> str:
    """Sends all requests as one Message Batch (max 100k). items = [(custom_id, user_message)]. Returns the batch id."""
    batch = client().messages.batches.create(requests=[
        {'custom_id': cid, 'params': request_params(task, msg)} for cid, msg in items
    ])
    logging.info(f'Submitted batch {batch.id} ({len(items)} requests)')
    return batch.id


def wait_batch(batch_id: str, poll_seconds: int = 60) -> None:
    """Checks the batch every poll_seconds until it has ended (most finish within 1 h, at most 24 h)."""
    while True:
        batch = client().messages.batches.retrieve(batch_id)
        counts = batch.request_counts
        if batch.processing_status == 'ended':
            logging.info(f'{batch_id} ended: {counts.succeeded} succeeded, {counts.errored} errored, '
                         f'{counts.expired} expired')
            return
        logging.info(f'{batch_id} {batch.processing_status}: {counts.processing} processing')
        time.sleep(poll_seconds)


def batch_results(batch_id: str) -> Iterator[tuple[str, dict | None, str | None]]:
    """Yields (custom_id, output, error) for each request. Results come in any order: match them by custom_id."""
    for result in client().messages.batches.results(batch_id):
        if result.result.type == 'succeeded':
            yield (result.custom_id, *parse_message(result.result.message))
        elif result.result.type == 'errored':
            yield result.custom_id, None, f'errored: {result.result.error.type}'
        else:
            yield result.custom_id, None, result.result.type    # canceled / expired: safe to re-run
