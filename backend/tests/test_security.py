"""로컬 서버 보호(기획서 9.2, 9.3)를 확인한다."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from figurevault.app import create_app
from figurevault.config import Settings
from tests.test_api import BASE_URL, ORIGIN, SHOP_URL, FakeFetcher


@pytest.fixture
def fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture
def client(settings: Settings, fetcher: FakeFetcher) -> Iterator[TestClient]:
    settings.static_dir.mkdir(parents=True)
    (settings.static_dir / "index.html").write_text(
        "<!doctype html><title>FigureVault</title><div id=root></div>", encoding="utf-8"
    )
    (settings.static_dir / "app.js").write_text("console.log('ok')", encoding="utf-8")
    with TestClient(create_app(settings, fetcher=fetcher), base_url=BASE_URL) as test_client:
        yield test_client


def post_item(client: TestClient, headers: dict[str, str]):
    return client.post("/api/items", json={"url": SHOP_URL.format(1001)}, headers=headers)


# --- Host 검사 ---


@pytest.mark.parametrize("host", ["127.0.0.1:47800", "localhost:47800", "LOCALHOST:47800"])
def test_local_hosts_are_accepted(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "attacker.example:47800",
        "attacker.example",
        "127.0.0.1",
        "127.0.0.1:8000",
        "localhost",
        "192.168.0.10:47800",
        "127.0.0.1.attacker.example:47800",
        "",
    ],
)
def test_other_hosts_are_refused(client: TestClient, host: str) -> None:
    for path in ("/api/health", "/api/items", "/"):
        response = client.get(path, headers={"Host": host})

        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


# --- Origin 검사 ---


@pytest.mark.parametrize("origin", ["http://127.0.0.1:47800", "http://localhost:47800"])
def test_own_origin_can_change_data(client: TestClient, origin: str) -> None:
    assert post_item(client, {"Origin": origin}).status_code == 201


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://attacker.example"},
        {"Origin": "http://127.0.0.1:5173"},
        {"Origin": "https://127.0.0.1:47800"},
        {"Origin": "http://127.0.0.1:47800.attacker.example"},
        {"Origin": "null"},
        {"Origin": ""},
        {"Referer": "http://127.0.0.1:47800/"},
    ],
)
def test_other_origins_cannot_change_data(
    client: TestClient, fetcher: FakeFetcher, headers: dict[str, str]
) -> None:
    created = post_item(client, headers)
    patched = client.patch("/api/items/1", json={"tracking": False}, headers=headers)

    assert created.status_code == 403
    assert patched.status_code == 403
    assert created.json()["error"]["code"] == "forbidden"
    assert fetcher.calls == []
    assert client.get("/api/items").json()["items"] == []


def test_reading_needs_no_origin(client: TestClient) -> None:
    assert client.get("/api/items").status_code == 200


def test_no_cors_headers_for_other_origins(client: TestClient) -> None:
    response = client.get("/api/items", headers={"Origin": "https://attacker.example"})
    preflight = client.options(
        "/api/items",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-origin" not in preflight.headers
    assert preflight.status_code == 405


# --- 응답 헤더 ---


def assert_protected(response) -> None:
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'self'" in csp
    assert "style-src 'self'" in csp
    assert "img-src 'self' https://maniahouse.co.kr" in csp
    assert "connect-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert "*" not in csp
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_every_response_carries_protection_headers(client: TestClient) -> None:
    assert_protected(client.get("/"))
    assert_protected(client.get("/app.js"))
    assert_protected(client.get("/api/items"))
    assert_protected(client.get("/api/nothing"))
    assert_protected(client.get("/api/health", headers={"Host": "attacker.example"}))
    assert_protected(post_item(client, {}))
    assert_protected(post_item(client, ORIGIN))


def test_unexpected_error_response_is_protected_too(client: TestClient, fetcher) -> None:
    fetcher.error = RuntimeError("예상하지 못한 오류")

    response = post_item(client, ORIGIN)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers["cache-control"] == "no-store"
    assert_protected(response)


@pytest.mark.parametrize("path", ["/a%2Ab", "/a%3Fb.js", "/%22x%22", "/" + "a" * 400])
def test_file_names_the_system_refuses_are_a_plain_404(client: TestClient, path: str) -> None:
    """Windows에서 파일 이름으로 쓸 수 없는 글자나 너무 긴 이름이 500이 되지 않는다."""
    response = client.get(path)

    assert response.status_code == 404
    assert "Traceback" not in response.text
    assert_protected(response)


def test_other_protection_headers(client: TestClient) -> None:
    response = client.get("/api/items")

    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert "base-uri 'none'" in response.headers["content-security-policy"]
    assert "form-action 'none'" in response.headers["content-security-policy"]


def test_api_responses_are_not_cached(client: TestClient) -> None:
    assert client.get("/api/items").headers["cache-control"] == "no-store"
    assert client.get("/").headers["cache-control"] == "no-cache"


# --- 화면 파일 ---


def test_serves_built_frontend(client: TestClient) -> None:
    page = client.get("/")
    script = client.get("/app.js")

    assert page.status_code == 200
    assert "FigureVault" in page.text
    assert page.headers["content-type"].startswith("text/html")
    assert script.status_code == 200


def test_stats_address_serves_the_same_screen_file(client: TestClient) -> None:
    """통계 화면 주소로 바로 열거나 새로 고쳐도 화면이 뜬다."""
    page = client.get("/stats")

    assert page.status_code == 200
    assert page.text == client.get("/").text
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["cache-control"] == "no-cache"
    assert_protected(page)
    assert client.get("/stats", headers={"Host": "attacker.example"}).status_code == 403
    assert client.post("/stats", headers=ORIGIN).status_code == 405


def test_detail_address_serves_the_same_screen_file(client: TestClient) -> None:
    """상세 화면 주소로 바로 열거나 새로 고쳐도 화면이 뜬다. 상품이 있는지는 화면이 확인한다."""
    page = client.get("/items/12")

    assert page.status_code == 200
    assert page.text == client.get("/").text
    assert page.headers["cache-control"] == "no-cache"
    assert_protected(page)
    assert client.get("/items/12", headers={"Host": "attacker.example"}).status_code == 403
    assert client.post("/items/12", headers=ORIGIN).status_code == 405
    # 숫자로 된 id만 화면 주소다.
    for path in ("/items/abc", "/items/12/extra", "/items/"):
        assert client.get(path).status_code == 404


def test_missing_file_is_a_plain_404(client: TestClient) -> None:
    response = client.get("/nothing.js")

    assert response.status_code == 404
    assert "Traceback" not in response.text


def test_cannot_read_files_outside_static_folder(client: TestClient, settings: Settings) -> None:
    (settings.data_dir / "secret.txt").write_text("secret", encoding="utf-8")

    paths = (
        "/..%2Fdata%2Fsecret.txt",
        "/%2e%2e/data/secret.txt",
        "/..%5Cdata%5Csecret.txt",
        "/%2e%2e%5c%2e%2e%5cdata%5csecret.txt",
        "/assets/..%2F..%2Fdata%2Fsecret.txt",
    )
    for path in paths:
        response = client.get(path)
        assert response.status_code in (400, 404)
        assert "secret" not in response.text


def test_explains_when_frontend_is_not_built(settings: Settings, fetcher: FakeFetcher) -> None:
    with TestClient(create_app(settings, fetcher=fetcher), base_url=BASE_URL) as client:
        response = client.get("/")

    assert response.status_code == 503
    assert "npm run build" in response.text
