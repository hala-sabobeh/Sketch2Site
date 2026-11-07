import re

from fastapi.testclient import TestClient


class _AuthedSocket:
    def __init__(self, inner, token):
        self.inner = inner
        self.token = token

    def __enter__(self):
        ws = self.inner.__enter__()
        ws.send_json({"type": "auth", "token": self.token})
        return ws

    def __exit__(self, *exc):
        return self.inner.__exit__(*exc)


class OwnerClient(TestClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner_tokens = {}

    def request(self, method, url, **kwargs):
        match = re.search(r"/api/projects/([\w-]+)", str(url))
        if match and match.group(1) in self.owner_tokens:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("X-Owner-Token", self.owner_tokens[match.group(1)])
            kwargs["headers"] = headers
        response = super().request(method, url, **kwargs)
        if method.upper() == "POST" and str(url).endswith("/api/projects") and response.status_code == 201:
            body = response.json()
            self.owner_tokens[body["id"]] = body["owner_token"]
        return response

    def websocket_connect(self, url, *args, **kwargs):
        inner = super().websocket_connect(url, *args, **kwargs)
        match = re.search(r"/ws/projects/([\w-]+)", url)
        return _AuthedSocket(inner, self.owner_tokens.get(match.group(1), "") if match else "")


def publish_site(client, project_id):
    client.post(f"/api/projects/{project_id}/approve")
    assert client.post(f"/api/projects/{project_id}/publish", json={"site_name": project_id}).status_code == 200
