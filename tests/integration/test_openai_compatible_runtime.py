import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from coding_agent_harness.cli import _runtime_from_workspace
from coding_agent_harness.model.credentials import PlaintextFileCredentialStore


def test_runtime_uses_local_openai_compatible_chat_endpoint_with_custom_model(tmp_path, monkeypatch):
    monkeypatch.setenv("LITTLE_CODE_PLAINTEXT_CREDENTIALS", "1")
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append(
                {
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "payload": payload,
                }
            )
            response = json.dumps(
                {
                    "id": "chatcmpl-local",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "relay completed",
                            }
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 2,
                        "total_tokens": 12,
                    },
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, _format, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        config_dir = tmp_path / ".coding-agent"
        config_dir.mkdir()
        (config_dir / "settings.toml").write_text(
            '[model]\nprovider = "openai_compatible"\n'
            'protocol = "chat_completions"\n'
            f'base_url = "http://127.0.0.1:{server.server_port}/v1"\n'
            'model = "relay/custom-model"\n',
            encoding="utf-8",
        )
        PlaintextFileCredentialStore(config_dir / "credentials.json").set(
            "openai_compatible",
            "local-relay-key",
        )

        runtime = _runtime_from_workspace(tmp_path, None)
        result = runtime.run_user_message("finish through the relay")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert result.status == "finished"
    assert result.final_message == "relay completed"
    assert len(received) == 1
    assert received[0]["path"] == "/v1/chat/completions"
    assert received[0]["authorization"] == "Bearer local-relay-key"
    assert received[0]["payload"]["model"] == "relay/custom-model"
    assert received[0]["payload"]["messages"][-1]["content"] == "finish through the relay"
    assert all(
        tool["function"]["name"] != "finish"
        for tool in received[0]["payload"]["tools"]
    )


def test_runtime_uses_local_openai_compatible_chat_sse_stream(tmp_path, monkeypatch):
    monkeypatch.setenv("LITTLE_CODE_PLAINTEXT_CREDENTIALS", "1")
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append(payload)
            events = [
                {
                    "id": "chatcmpl-stream-local",
                    "choices": [{"delta": {"content": "streamed "}}],
                },
                {
                    "id": "chatcmpl-stream-local",
                    "choices": [{"delta": {"content": "result"}}],
                },
                {
                    "id": "chatcmpl-stream-local",
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 2,
                        "total_tokens": 12,
                    },
                },
            ]
            body = b"".join(
                f"data: {json.dumps(event)}\n\n".encode("utf-8") for event in events
            ) + b"data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        config_dir = tmp_path / ".coding-agent"
        config_dir.mkdir()
        (config_dir / "settings.toml").write_text(
            '[model]\nprovider = "openai_compatible"\n'
            'protocol = "chat_completions"\n'
            f'base_url = "http://127.0.0.1:{server.server_port}/v1"\n'
            'model = "relay/stream-model"\nstream = true\n',
            encoding="utf-8",
        )
        PlaintextFileCredentialStore(config_dir / "credentials.json").set(
            "openai_compatible", "local-relay-key"
        )

        runtime = _runtime_from_workspace(tmp_path, None)
        result = runtime.run_user_message("stream through relay")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert result.status == "finished"
    assert result.final_message == "streamed result"
    assert received[0]["stream"] is True
    assert received[0]["stream_options"] == {"include_usage": True}
