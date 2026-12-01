# API 정의

화면과 서버가 주고받는 내용을 정한다. 이 문서가 프런트엔드와 백엔드의 공통 기준이다.

| 항목 | 내용 |
| --- | --- |
| 기준일 | 2026-11-30 |
| 범위 | 단계 1(등록과 목록). 단계 2·3의 API는 그 단계에서 추가 |

## 1. 공통

- 주소는 `http://127.0.0.1:47800/api`로 시작한다. 화면도 같은 서버가 제공하므로 화면에서는 `/api/...`로 부른다
- 요청과 응답의 본문은 JSON이다. 본문이 있는 요청은 `Content-Type: application/json`을 보낸다
- 시각은 UTC 기준 ISO 8601 문자열이다. 예: `2026-11-30T04:00:12Z`
- 금액은 원 단위 정수다
- 서버는 `Host`가 `127.0.0.1:47800` 또는 `localhost:47800`이 아닌 요청을 거절한다
- 데이터를 바꾸는 요청(`POST`, `PATCH`)은 `Origin`이 `http://127.0.0.1:47800` 또는 `http://localhost:47800`일 때만 받는다. `Origin`이 없어도 거절한다

## 2. 상품

### 2.1 상품 객체

```json
{
  "id": 1,
  "product_no": 26813,
  "name": "[예약판매] 상품명",
  "image_url": "https://maniahouse.co.kr/web/product/big/202611/example.jpg",
  "shop_url": "https://maniahouse.co.kr/product/detail.html?product_no=26813",
  "status": "wishlist",
  "tracking": true,
  "price": 32900,
  "sold_out": false,
  "last_fetched_at": "2026-11-30T04:00:12Z",
  "created_at": "2026-11-29T11:20:00Z"
}
```

| 속성 | 형식 | 설명 |
| --- | --- | --- |
| `id` | 정수 | 도구 안에서 쓰는 번호 |
| `product_no` | 정수 | 샵의 상품 번호 |
| `name` | 문자열 | 상품명. 1~200자 |
| `image_url` | 문자열 또는 `null` | 샵의 이미지 주소. 없으면 `null` |
| `shop_url` | 문자열 | 샵 상품 페이지 주소. 서버가 상품 번호로 만든 값 |
| `status` | `wishlist`, `reserved`, `owned` | 위시리스트, 예약, 보유 |
| `tracking` | 불리언 | 가격 추적 여부 |
| `price` | 정수 또는 `null` | 마지막으로 수집한 판매가 |
| `sold_out` | 불리언 또는 `null` | 마지막으로 수집한 품절 여부 |
| `last_fetched_at` | 시각 또는 `null` | 마지막 수집 성공 시각 |
| `created_at` | 시각 | 등록 시각 |

### 2.2 목록 조회

`GET /api/items`

최근에 등록한 상품이 앞에 온다.

```json
{
  "items": [],
  "tracked_count": 0,
  "tracked_limit": 50
}
```

### 2.3 등록

`POST /api/items`

```json
{ "url": "https://maniahouse.co.kr/product/detail.html?product_no=26813" }
```

- 서버가 주소를 검증하고 상품 번호를 뽑아, 샵에 요청을 한 번 보내 상품명·이미지·판매가·품절 여부를 가져온다
- 앞선 요청과 10초 간격을 지키느라 응답까지 10여 초가 걸릴 수 있다
- 성공하면 `201`과 상품 객체를 돌려준다. 새 상품의 상태는 `wishlist`, 추적은 켜짐이다
- 이미 등록한 상품이거나 추적 한도에 걸리면 샵에 요청을 보내지 않고 거절한다

받는 주소 형식은 두 가지다.

- `https://maniahouse.co.kr/product/detail.html?product_no=<번호>` (다른 쿼리 값이 붙어 있어도 됨)
- `https://maniahouse.co.kr/product/<상품명>/<번호>/` (뒤에 `category/...`가 붙어 있어도 됨)

### 2.4 수정

`PATCH /api/items/<id>`

바꿀 속성만 보낸다. 성공하면 `200`과 상품 객체를 돌려준다.

```json
{ "name": "새 이름", "status": "owned", "tracking": false }
```

| 속성 | 규칙 |
| --- | --- |
| `name` | 앞뒤 공백을 뺀 1~200자 |
| `status` | `wishlist`, `reserved`, `owned` 중 하나 |
| `tracking` | 불리언 |

- `status`를 `owned`로 바꾸면 추적이 꺼진다. 같은 요청에 `tracking: true`를 함께 보내면 그 값을 따른다
- 추적을 켤 때 추적 중인 상품이 이미 50개면 거절한다
- 빈 본문은 거절한다

## 3. 수집 현황

`GET /api/collector`

```json
{
  "requests_today": 3,
  "daily_limit": 100,
  "paused_today": false
}
```

- `requests_today`: 오늘(PC의 현지 날짜 기준) 샵에 보낸 요청 수
- `paused_today`: 샵의 거절 응답(403, 429, 503)을 받아 오늘 수집을 멈춘 상태인지

## 4. 상태 확인

`GET /api/health`

```json
{ "app": "FigureVault", "version": "0.1.0" }
```

실행할 때 포트를 이미 쓰고 있는 쪽이 FigureVault인지 확인하는 데 쓴다.

## 5. 오류

오류 응답의 형식은 하나다. `message`는 화면에 그대로 보여 줄 수 있는 문장이다.

```json
{ "error": { "code": "invalid_url", "message": "매니아하우스 상품 주소가 아닙니다. 상품 페이지의 주소를 붙여 넣어 주세요." } }
```

| 코드 | HTTP | 언제 | 문구 |
| --- | --- | --- | --- |
| `invalid_url` | 400 | 등록한 주소가 매니아하우스 상품 주소 형식이 아님 | 매니아하우스 상품 주소가 아닙니다. 상품 페이지의 주소를 붙여 넣어 주세요. |
| `duplicate_item` | 409 | 이미 등록한 상품 | 이미 등록한 상품입니다. |
| `tracking_limit` | 409 | 추적 중인 상품이 50개 | 추적할 수 있는 상품은 50개까지입니다. 다른 상품의 추적을 끈 뒤 다시 시도해 주세요. |
| `product_not_found` | 404 | 샵에 그 번호의 상품이 없음 | 샵에서 이 상품을 찾을 수 없습니다. 주소를 확인해 주세요. |
| `item_not_found` | 404 | 수정하려는 상품이 없음 | 상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요. |
| `daily_limit` | 429 | 오늘 요청 상한(100회)에 도달 | 오늘 샵에 보낼 수 있는 요청을 모두 썼습니다. 내일 다시 시도해 주세요. |
| `shop_refused` | 503 | 샵이 요청을 거절했거나, 오늘 이미 거절을 받아 수집이 멈춤 | 샵이 요청을 거절해 오늘은 수집을 멈췄습니다. 내일 다시 시도해 주세요. |
| `fetch_failed` | 502 | 샵에 연결하지 못했거나 예상하지 못한 응답 | 샵에서 상품 정보를 가져오지 못했습니다. 잠시 뒤 다시 시도해 주세요. |
| `parse_failed` | 502 | 상품 페이지에서 가격이나 품절 여부를 읽지 못함 | 상품 페이지에서 가격을 읽지 못했습니다. 샵 페이지 구조가 바뀌었을 수 있습니다. |
| `validation_error` | 422 | 요청 본문의 형식이나 값의 범위가 맞지 않음 | 입력한 값을 확인해 주세요. |
| `forbidden` | 403 | `Host` 또는 `Origin` 검사에 걸림 | 허용되지 않은 요청입니다. |
| `not_found` | 404 | 없는 API 주소 | 요청한 주소를 찾을 수 없습니다. |
| `method_not_allowed` | 405 | 그 주소가 받지 않는 요청 방식 | 허용되지 않은 요청 방식입니다. |
| `internal_error` | 500 | 서버 안의 예상하지 못한 오류 | 처리 중 문제가 생겼습니다. 다시 시도해 주세요. |

오류 응답에는 내부 경로나 스택 정보를 넣지 않는다.
