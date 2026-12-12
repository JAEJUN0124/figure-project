# API 정의

화면과 서버가 주고받는 내용을 정한다. 이 문서가 프런트엔드와 백엔드의 공통 기준이다.

| 항목 | 내용 |
| --- | --- |
| 기준일 | 2026-12-12 |
| 범위 | 단계 1(등록과 목록)과 이름 검색, 단계 2(가격 수집과 그래프), 단계 3(구매 기록과 지출) |

## 1. 공통

- 주소는 `http://127.0.0.1:47800/api`로 시작한다. 화면도 같은 서버가 제공하므로 화면에서는 `/api/...`로 부른다
- 요청과 응답의 본문은 JSON이다. 본문이 있는 요청은 `Content-Type: application/json`을 보낸다
- 시각은 UTC 기준 ISO 8601 문자열이다. 예: `2026-11-30T04:00:12Z`
- 날짜는 `2026-11-03` 형식의 문자열이고 PC의 현지 날짜다
- 금액은 원 단위 정수다
- 서버는 `Host`가 `127.0.0.1:47800` 또는 `localhost:47800`이 아닌 요청을 거절한다
- `POST`, `PATCH` 요청은 `Origin`이 `http://127.0.0.1:47800` 또는 `http://localhost:47800`일 때만 받는다. `Origin`이 없어도 거절한다. 데이터를 바꾸는 요청과 샵에 요청을 보내는 검색이 여기에 든다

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
  "first_price": 34900,
  "lowest_price": 32900,
  "data_status": "ok",
  "purchase_price": null,
  "purchase_date": null,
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
| `first_price` | 정수 또는 `null` | 등록할 때 읽은 판매가. 가격 기록의 첫 값 |
| `lowest_price` | 정수 또는 `null` | 기록된 판매가 가운데 가장 낮은 값 |
| `data_status` | 아래 표의 값 | 가격 기록의 상태 ([기획서 4장](spec.md#4-가격-데이터-기준)) |
| `purchase_price` | 정수 또는 `null` | 구매금액. 적지 않았으면 `null` |
| `purchase_date` | 날짜 또는 `null` | 구매일. 적지 않았으면 `null` |
| `last_fetched_at` | 시각 또는 `null` | 마지막 수집 성공 시각 |
| `created_at` | 시각 | 등록 시각 |

등록 때 대비 변동은 `price - first_price`다. 화면이 계산한다.

`data_status`는 다음 가운데 하나다. 위에 있는 것이 먼저다.

| 값 | 뜻 |
| --- | --- |
| `untracked` | 추적을 꺼 둔 상품. 수집하지 않으므로 아래 상태를 따지지 않는다 |
| `halted` | 샵이 3일 연속 거절해 수집이 중지된 상태 ([3장](#3-수집-현황)) |
| `failed` | 수집이 3회 연속 실패 |
| `stale` | 마지막 수집 성공 뒤 36시간이 넘음 |
| `ok` | 정상 |

품절은 `sold_out`으로 따로 알린다.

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
- 바로 앞 요청과 1초 간격을 지킨다. 응답까지는 보통 1~2초가 걸린다
- 하루 1회 수집이 도는 중이어도 수집 뒤에 줄 서지 않는다. 수집이 다음 요청까지 10초를 기다리는 사이에 먼저 나가고, 수집은 그 뒤로 10초를 다시 기다린다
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

```json
{ "purchase_price": 330000, "purchase_date": "2026-11-03" }
```

| 속성 | 규칙 |
| --- | --- |
| `name` | 앞뒤 공백을 뺀 1~200자 |
| `status` | `wishlist`, `reserved`, `owned` 중 하나 |
| `tracking` | 불리언 |
| `purchase_price` | 0 이상 1억 이하의 정수. `null`을 보내면 지운다 |
| `purchase_date` | 2000-01-01부터 오늘까지의 날짜. `null`을 보내면 지운다 |

- `status`를 `owned`로 바꾸면 추적이 꺼진다. 같은 요청에 `tracking: true`를 함께 보내면 그 값을 따른다
- 추적을 켤 때 추적 중인 상품이 이미 50개면 거절한다
- 추적을 다시 켠 상품은 다음 수집 때(그날 이미 수집을 시도했으면 다음 날) 수집한다
- 구매금액과 구매일은 상태와 상관없이 저장되고, 상태를 `owned`에서 다른 값으로 바꿔도 지워지지 않는다. 통계는 `owned`인 상품의 값만 더한다
- `null`은 `purchase_price`와 `purchase_date`에만 보낼 수 있다
- 빈 본문은 거절한다

### 2.5 이름으로 찾기

`POST /api/search`

```json
{ "keyword": "넨도로이드 미쿠" }
```

샵의 검색 결과 첫 페이지를 한 번 요청해 돌려준다. 결과는 저장하지 않는다.

```json
{
  "keyword": "넨도로이드 미쿠",
  "total": 110,
  "results": [
    {
      "product_no": 26873,
      "name": "[예약판매] 상품명",
      "image_url": "https://maniahouse.co.kr/web/product/medium/202611/example.jpg",
      "price": 79800,
      "shop_url": "https://maniahouse.co.kr/product/detail.html?product_no=26873",
      "registered": false
    }
  ]
}
```

| 속성 | 형식 | 설명 |
| --- | --- | --- |
| `keyword` | 문자열 | 서버가 실제로 쓴 검색어. 앞뒤 공백을 빼고 이어진 공백을 하나로 줄인 값 |
| `total` | 정수 또는 `null` | 샵이 알려 준 전체 결과 수. 읽지 못하면 `null` |
| `results` | 배열 | 첫 페이지의 상품. 샵이 보여 준 순서이고 최대 30개(샵은 한 페이지에 21개) |
| `results[].price` | 정수 또는 `null` | 검색 결과에 표시된 가격. 참고용이며 저장하지 않는다 |
| `results[].registered` | 불리언 | 이미 등록한 상품인지 |

- `keyword`는 앞뒤 공백을 뺀 1~50자다
- 데이터를 바꾸지 않지만 샵에 요청을 보내므로 `GET`이 아닌 `POST`로 받고 `Origin` 검사를 거친다
- 결과가 없으면 `total`은 `0`, `results`는 빈 배열이다
- 결과의 상품을 등록하려면 그 줄의 `shop_url`을 [등록](#23-등록)의 `url`로 보낸다
- 바로 앞 요청과 1초 간격을 지킨다. 하루 요청 상한에 포함된다

### 2.6 상세 조회

`GET /api/items/<id>`

상품 하나와 그 상품의 가격 기록 전체다. 상세 화면이 쓴다. 저장된 값만 읽고 샵에는 요청을 보내지 않는다.

```json
{
  "item": {},
  "history": [
    { "fetched_at": "2026-11-29T11:20:00Z", "price": 34900, "sold_out": false },
    { "fetched_at": "2026-11-30T04:00:12Z", "price": 32900, "sold_out": false }
  ]
}
```

- `item`은 [상품 객체](#21-상품-객체)다
- `history`는 수집에 성공한 시점의 값이고 오래된 것이 앞에 온다. 수집하지 못한 날은 들어 있지 않다
- 기간(1개월, 3개월, 전체)은 화면이 골라서 보여 준다
- 없는 상품이면 `item_not_found`다

## 3. 수집 현황

`GET /api/collector`

```json
{
  "requests_today": 3,
  "daily_limit": 100,
  "paused_today": false,
  "halted": false
}
```

- `requests_today`: 오늘(PC의 현지 날짜 기준) 샵에 보낸 요청 수
- `paused_today`: 샵의 거절 응답(403, 429, 503)을 받아 오늘 수집을 멈춘 상태인지
- `halted`: 샵이 3일 연속 거절해 수집이 중지된 상태인지. 샵에 요청을 보낸 날을 기준으로 세며, 사용자가 풀 때까지 이어진다. 그동안은 수집, 등록, 검색 모두 샵에 요청을 보내지 않는다

### 3.1 수집 다시 켜기

`POST /api/collector/resume`

본문은 없다. 중지 상태를 풀고 위와 같은 수집 현황을 돌려준다. 중지 상태가 아니면 아무것도 바꾸지 않고 그대로 성공한다. 그때까지 센 연속 거절도 그대로다.

- 오늘 이미 거절 응답을 받았다면 `paused_today`는 그대로다. 수집은 다음 날부터 다시 시도한다
- 푼 뒤에 다시 3일 연속 거절되면 다시 중지된다

### 3.2 하루 1회 수집

API가 아니라 서버 안에서 도는 작업이다. 화면이 알아야 할 동작만 적는다.

- 추적 중인 상품을 하루에 한 번, 새벽 4시(PC의 현지 시각) 이후에 수집한다. 그 시각에 꺼져 있었으면 다음에 실행했을 때 수집한다
- 그날 이미 수집을 시도한 상품은 다시 수집하지 않는다. 등록도 그날의 수집으로 센다
- 수집에 성공하면 가격 기록이 하나 늘고 `last_fetched_at`이 바뀐다. 실패하면 값은 그대로 두고, 3회 연속 실패하면 `data_status`가 `failed`가 된다
- 샵에 연결조차 하지 못했으면(네트워크가 끊긴 경우) 실패로 세지 않는다. 수집을 멈췄다가 한 시간 뒤에 다시 시도한다
- 요청 사이에 10초를 두므로 50개를 수집하는 데 8분쯤 걸린다. 그동안 목록의 값이 상품마다 차례로 바뀐다

### 3.3 통계

`GET /api/stats`

등록한 상품을 합친 값과 수집 현황이다. 통계 화면이 쓴다. 저장된 값만 더하고 샵에는 요청을 보내지 않는다.

```json
{
  "wanted": {
    "amount": 1498900,
    "change": 19000,
    "wishlist": { "count": 3, "amount": 600900 },
    "reserved": { "count": 2, "amount": 898000 }
  },
  "owned": { "count": 7, "amount": 2184000, "this_year_amount": 1839000 },
  "changed_items": [],
  "spending": [
    {
      "year": 2026,
      "amount": 1839000,
      "count": 6,
      "months": [0, 0, 189000, 0, 0, 248000, 0, 0, 399000, 259000, 744000, 0]
    }
  ],
  "collection": {
    "tracked_count": 5,
    "tracked_limit": 50,
    "requests_today": 5,
    "daily_limit": 100,
    "paused_today": false,
    "halted": false,
    "stale_count": 1,
    "failed_count": 1,
    "last_fetched_at": "2026-12-01T03:00:12Z"
  }
}
```

- `wanted`: 살 것. `amount`는 위시리스트와 예약 상품의 마지막 수집 가격을 더한 값이다. 품절인 상품도 그 가격으로 더하고, 가격을 모르는 상품은 개수에만 넣는다
- `wanted.change`: 위시리스트와 예약 상품의 등록 때 대비 변동(`price - first_price`)을 더한 값. 내렸으면 음수다
- `owned`: 산 것. `count`는 보유 상품 수, `amount`는 보유 상품의 구매금액을 더한 값이다. 구매금액을 적지 않은 상품은 개수에만 넣는다. `this_year_amount`는 그 가운데 구매일이 올해(PC의 현지 날짜 기준)인 것의 합이다
- `changed_items`: 위시리스트와 예약 상품 가운데 가격이 등록 때와 다르거나 품절인 것. [상품 객체](#21-상품-객체)의 배열이고 최근에 등록한 상품이 앞에 온다. 내림·오름·품절로 나누는 것은 화면이 한다
- `spending`: 연도별 지출. 보유 상품 가운데 구매금액과 구매일을 모두 적은 것만 센다. 구매가 있는 해만 들어 있고 최근 해가 앞에 온다. `months`는 1월부터 12월까지의 구매금액 12개다
- `collection.stale_count`, `collection.failed_count`: 추적 중인 상품 가운데 `data_status`가 `stale`, `failed`인 것의 수
- `collection.last_fetched_at`: 상품들의 마지막 수집 성공 시각 가운데 가장 늦은 것. 등록한 상품이 없으면 `null`
- `collection`의 나머지 값은 [목록 조회](#22-목록-조회)의 `tracked_count`·`tracked_limit`, 위 수집 현황의 값과 같다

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
| `item_not_found` | 404 | 수정하거나 상세 조회하려는 상품이 없음 | 상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요. |
| `daily_limit` | 429 | 오늘 요청 상한(100회)에 도달 | 오늘 샵에 보낼 수 있는 요청을 모두 썼습니다. 내일 다시 시도해 주세요. |
| `shop_refused` | 503 | 샵이 요청을 거절했거나, 오늘 이미 거절을 받아 수집이 멈춤 | 샵이 요청을 거절해 오늘은 수집을 멈췄습니다. 내일 다시 시도해 주세요. |
| `collection_halted` | 503 | 샵이 3일 연속 거절해 수집이 중지된 상태에서 등록이나 검색을 함 | 샵이 3일 연속 요청을 거절해 수집을 중지했습니다. 통계 화면에서 다시 켤 수 있습니다. |
| `fetch_failed` | 502 | 샵에 연결하지 못했거나 예상하지 못한 응답 | 샵에서 상품 정보를 가져오지 못했습니다. 잠시 뒤 다시 시도해 주세요. |
| `parse_failed` | 502 | 상품 페이지에서 가격이나 품절 여부를 읽지 못함 | 상품 페이지에서 가격을 읽지 못했습니다. 샵 페이지 구조가 바뀌었을 수 있습니다. |
| `search_parse_failed` | 502 | 검색 결과 페이지를 읽지 못함 | 검색 결과를 읽지 못했습니다. 상품 주소를 붙여 넣어 등록해 주세요. |
| `validation_error` | 422 | 요청 본문의 형식이나 값의 범위가 맞지 않음 | 입력한 값을 확인해 주세요. |
| `forbidden` | 403 | `Host` 또는 `Origin` 검사에 걸림 | 허용되지 않은 요청입니다. |
| `not_found` | 404 | 없는 API 주소 | 요청한 주소를 찾을 수 없습니다. |
| `method_not_allowed` | 405 | 그 주소가 받지 않는 요청 방식 | 허용되지 않은 요청 방식입니다. |
| `internal_error` | 500 | 서버 안의 예상하지 못한 오류 | 처리 중 문제가 생겼습니다. 다시 시도해 주세요. |

오류 응답에는 내부 경로나 스택 정보를 넣지 않는다.
