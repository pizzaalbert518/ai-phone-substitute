from typing import Any

import requests

from config import Settings


class MiniMaxAPIError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class MiniMaxClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {settings.api_key}",
            }
        )

    def _url(self, path: str) -> str:
        return f"{self.settings.api_base}{path}"

    def post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.session.post(
            self._url(path),
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=120,
        )
        return self._parse_json_response(response)

    def post_multipart(
        self,
        path: str,
        data: dict[str, str],
        files: dict[str, tuple[str, bytes, str]],
    ) -> dict[str, Any]:
        response = self.session.post(
            self._url(path),
            data=data,
            files=files,
            timeout=120,
        )
        return self._parse_json_response(response)

    def get_json(self, path: str) -> dict[str, Any]:
        response = self.session.get(self._url(path), timeout=60)
        return self._parse_json_response(response)

    def _parse_json_response(self, response: requests.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise MiniMaxAPIError(
                f"Invalid JSON response ({response.status_code}): {response.text[:300]}",
                status_code=response.status_code,
            ) from exc

        if not response.ok:
            raise MiniMaxAPIError(
                f"HTTP {response.status_code}: {payload}",
                status_code=response.status_code,
                payload=payload,
            )

        base_resp = payload.get("base_resp")
        if isinstance(base_resp, dict):
            code = base_resp.get("status_code", 0)
            if code not in (0, None):
                raise MiniMaxAPIError(
                    f"MiniMax API error {code}: {base_resp.get('status_msg', payload)}",
                    status_code=code,
                    payload=payload,
                )

        return payload
