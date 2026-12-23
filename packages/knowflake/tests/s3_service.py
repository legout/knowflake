"""Loopback S3 fixture: Moto storage, independent boto3 client, and wire faults."""

import json
import socket
import threading
import time
import uuid
from collections.abc import Callable
from urllib.parse import parse_qs, unquote

import boto3
import moto.settings
from botocore.config import Config
from moto.moto_server.werkzeug_app import (
    DomainDispatcherApplication,
    create_backend_app,
)
from werkzeug.serving import make_server


class S3Service:
    def __init__(self):
        self.requests = []
        self.queries = []
        self.prefix_readers = set()
        self.fault: Callable[[str, str], str | None] | None = None
        self.app = DomainDispatcherApplication(create_backend_app)
        self.server = make_server("127.0.0.1", 0, self._record, threaded=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"
        self.bucket = "publication-" + uuid.uuid4().hex
        self.client = self.client_for("fixture-key", "fixture-secret")
        self.client.create_bucket(Bucket=self.bucket)
        self.requests.clear()
        self.queries.clear()

    def client_for(self, key, secret, service="s3"):
        return boto3.client(service, endpoint_url=self.endpoint, region_name="us-east-1",
                            aws_access_key_id=key, aws_secret_access_key=secret,
                            config=Config(retries={"max_attempts": 0}, s3={"addressing_style": "path"}))

    def _record(self, environ, start_response):
        method = environ["REQUEST_METHOD"]
        path = unquote(environ["PATH_INFO"])
        conditions = {name: environ[key] for name, key in
                      (("if-match", "HTTP_IF_MATCH"), ("if-none-match", "HTTP_IF_NONE_MATCH")) if key in environ}
        self.requests.append((method, path, conditions))
        self.queries.append(parse_qs(environ.get("QUERY_STRING", "")))
        auth = environ.get("HTTP_AUTHORIZATION", "")
        restricted = any(f"Credential={key}/" in auth for key in self.prefix_readers)
        list_prefix = self.queries[-1].get("prefix", [""])[0]
        if restricted and (method not in ("GET", "HEAD") or
                           not (path.startswith(f"/{self.bucket}/manuals/") or
                                (path.rstrip("/") == f"/{self.bucket}" and list_prefix.startswith("manuals/")))):
            body = b"<Error><Code>AccessDenied</Code></Error>"
            start_response("403 Forbidden", [("Content-Length", str(len(body)))])
            return [body]
        action = self.fault(method, path) if self.fault else None
        if action in ("fail", "echo", "echo-path"):
            message = path.encode() if action == "echo-path" else b"fixture-key"
            body = b"failure" if action == "fail" else b"<Error><Code>AccessDenied</Code><Message>" + message + b"</Message></Error>"
            start_response("500 Internal Server Error" if action == "fail" else "403 Forbidden", [("Content-Length", str(len(body)))])
            return [body]
        if action == "slow":
            body = b"".join(self.app(environ, start_response))

            def chunks():
                size = max(1, len(body) // 4)
                for offset in range(0, len(body), size):
                    if offset:
                        time.sleep(0.4)
                    yield body[offset:offset + size]

            return chunks()
        if action == "cut":
            environ["wsgi.input"].read(min(32, int(environ.get("CONTENT_LENGTH") or 0)))
            environ["werkzeug.socket"].shutdown(socket.SHUT_RDWR)
            raise ConnectionAbortedError("injected upload cut")
        if action == "drop":
            response = self.app(environ, lambda status, headers, exc_info=None: None)
            try:
                list(response)
            finally:
                if hasattr(response, "close"):
                    response.close()
            environ["werkzeug.socket"].shutdown(socket.SHUT_RDWR)
            raise ConnectionAbortedError("injected lost response")
        return self.app(environ, start_response)

    def objects(self):
        result = {}
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket)
        for page in pages:
            for item in page.get("Contents", []):
                key = item["Key"]
                result[key] = self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        return result

    def enforce_read_only(self, *, objects_only=False, prefix_only=False):
        iam = self.client_for("fixture-key", "fixture-secret", "iam")
        user = "reader-" + uuid.uuid4().hex
        iam.create_user(UserName=user)
        key = iam.create_access_key(UserName=user)["AccessKey"]
        if prefix_only:
            statements = [
                {"Effect": "Allow", "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{self.bucket}/manuals/*"},
                {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": f"arn:aws:s3:::{self.bucket}",
                 "Condition": {"StringLike": {"s3:prefix": "manuals/*"}}},
                {"Effect": "Deny", "Action": "s3:PutObject", "Resource": "*"}]
        else:
            statements = [
                {"Effect": "Allow", "Action": ["s3:GetObject"] if objects_only else
                 ["s3:GetObject", "s3:ListBucket"],
                 "Resource": f"arn:aws:s3:::{self.bucket}/manuals/*" if objects_only else "*"},
                {"Effect": "Deny", "Action": ["s3:PutObject", *(["s3:ListBucket"] if objects_only else [])],
                 "Resource": "*"}]
        iam.put_user_policy(UserName=user, PolicyName="read-only", PolicyDocument=json.dumps({
            "Version": "2012-10-17", "Statement": statements}))
        moto.settings.INITIAL_NO_AUTH_ACTION_COUNT = 0
        if prefix_only:
            self.prefix_readers.add(key["AccessKeyId"])
        return key["AccessKeyId"], key["SecretAccessKey"]

    def close(self):
        moto.settings.INITIAL_NO_AUTH_ACTION_COUNT = float("inf")
        self.server.shutdown()
        self.thread.join(timeout=10)
        self.server.server_close()
