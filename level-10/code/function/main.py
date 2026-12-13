"""HTTP entry point for the private Cloud Function."""
import base64
import binascii
from functools import lru_cache
import json
import uuid

from botocore.exceptions import BotoCoreError, ClientError
from common import create_clients, log, missing_object, now, settings_from_env, validate_input

MAX_BODY_BYTES = 16 * 1024


@lru_cache(maxsize=1)
def runtime():
    return (settings_from_env(), *create_clients())


def reply(status, payload):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def handler(event, context):
    method = event.get("httpMethod")
    path = (event.get("queryStringParameters") or {}).get("route", "/")
    if method == "GET" and path in ("/", "/health"):
        return reply(200, {"status": "ok", "service": "hw4-functions"})
    if method == "POST" and path == "/tasks":
        try:
            body = event.get("body") or ""
            body = base64.b64decode(body, validate=True) if event.get("isBase64Encoded") else body.encode()
            if len(body) > MAX_BODY_BYTES:
                return reply(413, {"error": "request_too_large"})
            text, delay = validate_input(json.loads(body))
        except (ValueError, TypeError, UnicodeError, binascii.Error):
            return reply(400, {"error": "invalid_task"})
        settings, sqs, _ = runtime()
        task = {"task_id": uuid.uuid4().hex, "text": text, "delay_seconds": delay, "created_at": now()}
        try:
            sqs.send_message(QueueUrl=settings.queue_url, MessageBody=json.dumps(task, ensure_ascii=False))
        except (BotoCoreError, ClientError) as error:
            log("enqueue_failed", error=str(error))
            return reply(503, {"error": "queue_unavailable"})
        log("accepted", task_id=task["task_id"])
        return reply(202, {"task_id": task["task_id"], "status": "accepted"})
    if method == "GET" and path.startswith("/tasks/"):
        try:
            task_id = uuid.UUID(path.removeprefix("/tasks/")).hex
        except ValueError:
            return reply(400, {"error": "invalid_task_id"})
        settings, _, s3 = runtime()
        try:
            response = s3.get_object(Bucket=settings.result_bucket, Key=settings.result_key(task_id))
            with response["Body"] as stream:
                return reply(200, json.loads(stream.read()))
        except ClientError as error:
            if missing_object(error):
                return reply(404, {"task_id": task_id, "status": "not_ready_or_unknown"})
            log("result_read_failed", task_id=task_id, error=str(error))
        except (BotoCoreError, ValueError) as error:
            log("result_read_failed", task_id=task_id, error=str(error))
        return reply(503, {"error": "storage_unavailable"})
    return reply(404, {"error": "not_found"})
