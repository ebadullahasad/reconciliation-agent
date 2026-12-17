import os
from functools import lru_cache

import boto3


@lru_cache(maxsize=1)
def _client():
    return boto3.client(
        "sqs",
        region_name=os.environ["AWS_REGION"],
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
    )


def _queue_url() -> str:
    return os.environ["SQS_QUEUE_URL"]


def receive_messages(max_messages: int = 5, wait_seconds: int = 20) -> list[dict]:
    """Long poll: waits up to `wait_seconds` for a message instead of hammering
    the API. Each message carries its ApproximateReceiveCount so the worker
    knows which delivery attempt this is."""
    response = _client().receive_message(
        QueueUrl=_queue_url(),
        MaxNumberOfMessages=max_messages,
        WaitTimeSeconds=wait_seconds,
        MessageSystemAttributeNames=["ApproximateReceiveCount"],
    )
    return response.get("Messages", [])


def delete_message(receipt_handle: str) -> None:
    _client().delete_message(QueueUrl=_queue_url(), ReceiptHandle=receipt_handle)
