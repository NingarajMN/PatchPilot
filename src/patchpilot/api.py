"""Credentialed requests are made only by the parent process."""


def request_json(method: str, url: str, token: str, payload: dict | None = None) -> dict:
    try:
        import httpx
    except ImportError as exc:
        raise ValueError("Install requirements.txt for network integrations") from exc
    try:
        response = httpx.request(method, url, headers={"Authorization": f"Bearer {token}",
                                 "Accept": "application/json"}, json=payload, timeout=45,
                                 follow_redirects=False)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"{method} {url} returned HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise ValueError(f"{method} {url} failed: {type(exc).__name__}") from exc
