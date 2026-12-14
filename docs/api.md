# API 정의

화면과 서버가 주고받는 내용을 정한다. 이 문서가 프런트엔드와 백엔드의 공통 기준이다.

| 항목 | 내용 |
| --- | --- |
| 기준일 | 2026-12-14 |
| 범위 | 단계 1(등록과 목록)과 이름 검색, 단계 2(가격 수집과 그래프), 단계 3(구매 기록과 지출), 단계 5(삭제, 수량과 결제 기록, 7일 전 비교, 백업, 설정) |

## 1. 공통

- 주소는 `http://127.0.0.1:47800/api`로 시작한다. 화면도 같은 서버가 제공하므로 화면에서는 `/api/...`로 부른다
- 요청과 응답의 본문은 JSON이다. 본문이 있는 요청은 `Content-Type: application/json`을 보낸다
- 시각은 UTC 기준 ISO 8601 문자열이다. 예: `2026-11-30T04:00:12Z`
- 날짜는 `2026-11-03` 형식의 문자열이고 PC의 현지 날짜다
- 금액은 원 단위 정수다
- 서버는 `Host`가 `127.0.0.1:47800` 또는 `localhost:47800`이 아닌 요청을 거절한다
- `POST`, `PATCH`, `DELETE` 요청은 `Origin`이 `http://127.0.0.1:47800` 또는 `http://localhost:47800`일 때만 받는다. `Origin`이 없어도 거절한다. 데이터를 바꾸는 요청과 샵에 요청을 보내는 검색이 여기에 든다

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
  "first_sold_out": false,
  "week_ago_price": 34900,
  "week_ago_sold_out": false,
  "lowest_price": 32900,
  "data_status": "ok",
  "quantity": 1,
  "paid_amount": 0,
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
| `first_sold_out` | 불리언 또는 `null` | 등록할 때 읽은 품절 여부 |
| `week_ago_price` | 정수 또는 `null` | 7일 전의 판매가. 지금부터 7일(168시간) 전까지의 가격 기록 가운데 마지막 값이고, 그런 기록이 없으면(등록한 지 7일이 안 됨) 첫 값 |
| `week_ago_sold_out` | 불리언 또는 `null` | 위와 같은 기록의 품절 여부 |
| `lowest_price` | 정수 또는 `null` | 기록된 판매가 가운데 가장 낮은 값 |
| `data_status` | 아래 표의 값 | 가격 기록의 상태 ([기획서 4장](spec.md#4-가격-데이터-기준)) |
| `quantity` | 정수 | 수량. 1~99, 처음에는 1 |
| `paid_amount` | 정수 | 이 상품의 결제 기록을 모두 더한 값. 없으면 0 |
| `last_fetched_at` | 시각 또는 `null` | 마지막 수집 성공 시각 |
| `created_at` | 시각 | 등록 시각 |

등록 때 대비 변동은 `price - first_price`, 7일 전 대비 변동은 `price - week_ago_price`다. 화면이 계산한다. 결제 기록의 낱낱은 [상세 조회](#26-상세-조회)가 준다.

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
{ "quantity": 2 }
```

| 속성 | 규칙 |
| --- | --- |
| `name` | 앞뒤 공백을 뺀 1~200자 |
| `status` | `wishlist`, `reserved`, `owned` 중 하나 |
| `tracking` | 불리언 |
| `quantity` | 1 이상 99 이하의 정수 |

- `status`를 `owned`로 바꾸면 추적이 꺼진다. 같은 요청에 `tracking: true`를 함께 보내면 그 값을 따른다
- 추적을 켤 때 추적 중인 상품이 이미 50개면 거절한다
- 추적을 다시 켠 상품은 다음 수집 때(그날 이미 수집을 시도했으면 다음 날) 수집한다
- 결제 기록은 이 요청으로 바꾸지 않는다. [결제 기록](#27-결제-기록)의 요청을 쓴다
- `null`은 어느 속성에도 보낼 수 없다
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
  ],
  "purchases": [
    { "id": 3, "amount": 30000, "date": "2026-10-02" },
    { "id": 7, "amount": 100000, "date": "2026-11-20" }
  ]
}
```

- `item`은 [상품 객체](#21-상품-객체)다
- `history`는 수집에 성공한 시점의 값이고 오래된 것이 앞에 온다. 수집하지 못한 날은 들어 있지 않다
- `purchases`는 이 상품의 결제 기록이다. 낸 날이 이른 것이 앞에 오고, 같은 날이면 먼저 적은 것이 앞이다
- 기간(1개월, 3개월, 전체)은 화면이 골라서 보여 준다
- 없는 상품이면 `item_not_found`다

### 2.7 결제 기록

상품 하나에 낸 돈을 여러 건 적는다. 예약금과 잔금을 따로 적거나 같은 상품을 여러 번 산 것을 적는 데 쓴다.

**더하기** `POST /api/items/<id>/purchases`

```json
{ "amount": 30000, "date": "2026-10-02" }
```

| 속성 | 규칙 |
| --- | --- |
| `amount` | 0 이상 1억 이하의 정수 |
| `date` | 2000-01-01부터 오늘까지의 날짜 |

**지우기** `DELETE /api/items/<id>/purchases/<결제 id>`

본문은 없다.

- 둘 다 성공하면 바뀐 뒤의 상품과 결제 기록 전체를 돌려준다. 더하기는 `201`, 지우기는 `200`이다

```json
{ "item": {}, "purchases": [] }
```

- 결제 기록은 상태와 상관없이 저장되고, 상태를 바꿔도 지워지지 않는다. 화면은 상태가 `reserved`이나 `owned`일 때만 입력칸을 보여 주고, 통계도 그 두 상태의 기록만 더한다
- 한 상품에 50건까지 적는다. 넘으면 `purchase_limit`이다
- 없는 상품이면 `item_not_found`, 그 상품에 없는 결제 id면 `purchase_not_found`다

### 2.8 삭제

`DELETE /api/items/<id>`

본문은 없다. 상품과 그 상품의 가격 기록, 결제 기록을 함께 지우고 `204`를 돌려준다. 되돌릴 수 없다.

- 없는 상품이면 `item_not_found`다
- 지운 상품은 [등록](#23-등록)으로 다시 등록할 수 있다. 이름, 상태, 수량, 가격 기록, 결제 기록은 물려받지 않는다
- 지운 상품의 `id`는 나중에 등록하는 다른 상품이 받을 수 있다. 화면은 지운 상품의 `id`를 기억해 두지 않는다
- 샵에는 요청을 보내지 않는다. 오늘 보낸 요청 수는 줄지 않는다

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
- `halted`: 샵이 3일 연속 거절해 수집이 중지된 상태인지. 샵의 응답을 받은 날을 기준으로 세며, 사용자가 풀 때까지 이어진다. 그동안은 수집, 등록, 검색 모두 샵에 요청을 보내지 않는다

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
    "reserved": { "count": 2, "amount": 768000, "paid_amount": 130000 }
  },
  "owned": { "count": 7, "amount": 2314000, "this_year_amount": 1969000 },
  "changed_items": [],
  "spending": [
    {
      "year": 2026,
      "amount": 1969000,
      "count": 8,
      "months": [0, 0, 189000, 0, 0, 248000, 0, 0, 399000, 289000, 844000, 0]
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

- `wanted`: 살 것. `amount`는 아래 `wishlist.amount`와 `reserved.amount`를 더한 값이다. 위시리스트는 `마지막 수집 가격 × 수량`, 예약은 거기서 이미 낸 돈을 뺀 남은 금액이다. 품절인 상품도 그 가격으로 더하고, 가격을 모르는 상품은 개수에만 넣는다
- `wanted.wishlist`, `wanted.reserved`: `count`는 그 상태인 상품의 수량을 더한 값이다. `reserved.amount`는 상품마다 `가격 × 수량 - 낸 돈`을 0보다 작아지지 않게 셈해 더한 남은 금액이고, `reserved.paid_amount`는 예약 상품의 결제 기록을 더한 값이다
- `wanted.change`: 위시리스트와 예약 상품의 등록 때 대비 변동(`(price - first_price) × 수량`)을 더한 값. 내렸으면 음수다
- `owned`: 산 것. `count`는 보유 상품의 수량을 더한 값, `amount`는 예약과 보유 상품의 결제 기록을 모두 더한 값이다. `this_year_amount`는 그 가운데 낸 날이 올해(PC의 현지 날짜 기준)인 것의 합이다
- `changed_items`: 위시리스트와 예약 상품 가운데 아래 어느 하나에 드는 것. [상품 객체](#21-상품-객체)의 배열이고 최근에 등록한 상품이 앞에 온다. 기준(등록 때, 7일 전)을 고르고 내림·오름·품절·재입고로 나누는 것은 화면이 한다
  - 가격이 등록 때와 다르다 (`price != first_price`)
  - 지금 품절이다 (`sold_out`)
  - 등록 때는 품절이었고 지금은 아니다 (`first_sold_out && !sold_out`)
  - 가격이 7일 전과 다르다 (`price != week_ago_price`)
  - 품절 여부가 7일 전과 다르다 (`sold_out != week_ago_sold_out`)
- `spending`: 연도별 지출. 예약과 보유 상품의 결제 기록을 낸 날의 해와 달로 나눠 더한다. 결제가 있는 해만 들어 있고 최근 해가 앞에 온다. `count`는 그 해의 결제 건수, `months`는 1월부터 12월까지 낸 돈 12개다
- `collection.stale_count`, `collection.failed_count`: 추적 중인 상품 가운데 `data_status`가 `stale`, `failed`인 것의 수
- `collection.last_fetched_at`: 상품들의 마지막 수집 성공 시각 가운데 가장 늦은 것. 등록한 상품이 없으면 `null`
- `collection`의 나머지 값은 [목록 조회](#22-목록-조회)의 `tracked_count`·`tracked_limit`, 위 수집 현황의 값과 같다

## 4. 상태 확인

`GET /api/health`

```json
{ "app": "FigureVault", "version": "0.2.0" }
```

실행할 때 포트를 이미 쓰고 있는 쪽이 FigureVault인지 확인하는 데 쓴다.

## 5. 설정

Windows용 실행 파일로 띄웠을 때만 쓸 수 있는 설정 두 가지다 ([기획서 F-07](spec.md#f-07-창-없이-실행과-알림)).

`GET /api/settings`

```json
{ "autostart": false, "notify": true }
```

| 속성 | 형식 | 설명 |
| --- | --- | --- |
| `autostart` | 불리언 또는 `null` | Windows에 로그인할 때 자동으로 실행하는지. Windows에 등록된 값을 그대로 읽는다 |
| `notify` | 불리언 또는 `null` | 가격 내림과 재입고를 Windows 알림으로 띄우는지. 처음에는 `true` |

- `null`은 지금 실행 방식에서는 쓸 수 없는 설정이라는 뜻이다. 화면은 그 설정을 보여 주지 않는다
  - `autostart`: Windows용 실행 파일이 아니면 `null` (개발 환경의 `python -m figurevault`, 다른 OS)
  - `notify`: 트레이 아이콘이 없으면 `null`

`PATCH /api/settings`

```json
{ "autostart": true }
```

- 바꿀 속성만 불리언으로 보낸다. 성공하면 `200`과 바뀐 뒤의 설정을 돌려준다
- 쓸 수 없는 설정을 바꾸려 하면 `not_available`이다. Windows가 시작 프로그램 등록을 막아 자동 실행을 바꾸지 못했을 때도 같다
- 빈 본문과 `null`은 거절한다

## 6. 백업

기록 전체를 파일 하나로 받고, 그 파일로 되돌린다 ([기획서 F-06](spec.md#f-06-백업과-되돌리기)).

### 6.1 백업 받기

`GET /api/backup`

백업 파일을 내려받는다. 응답은 JSON이고 `Content-Disposition: attachment; filename="figurevault-backup-2026-12-14.json"`이 붙는다. 날짜는 PC의 현지 날짜다. 샵에는 요청을 보내지 않는다.

```json
{
  "app": "FigureVault",
  "format": 1,
  "version": "0.2.0",
  "exported_at": "2026-12-14T09:00:00Z",
  "items": [
    {
      "product_no": 26813,
      "name": "[예약판매] 상품명",
      "image_url": "https://maniahouse.co.kr/web/product/big/202611/example.jpg",
      "status": "reserved",
      "tracking": true,
      "quantity": 1,
      "created_at": "2026-11-29T11:20:00Z",
      "last_fetched_at": "2026-12-14T04:00:12Z",
      "last_attempt_at": "2026-12-14T04:00:10Z",
      "consecutive_failures": 0,
      "prices": [
        { "fetched_at": "2026-11-29T11:20:00Z", "price": 34900, "sold_out": false }
      ],
      "purchases": [
        { "amount": 30000, "date": "2026-10-02" }
      ]
    }
  ]
}
```

- `items`는 등록한 순서다(먼저 등록한 상품이 앞). `prices`는 오래된 것이 앞에 온다
- 브라우저가 붙이는 `Sec-Fetch-Site`가 `same-origin`이나 `none`이 아니면 `forbidden`으로 거절한다. 다른 사이트의 페이지가 내려받기를 시키는 것을 받지 않으려는 것이다. 이 값을 보내지 않는 요청은 그대로 받는다
- 샵에 보낸 요청 기록과 수집 중지 상태, 설정은 들어 있지 않다

### 6.2 백업 파일 확인

`POST /api/backup/check`

본문은 백업 파일의 내용 그대로다. 아무것도 바꾸지 않고, 파일을 검증한 뒤 들어 있는 것의 수를 돌려준다. 되돌리기 전에 화면이 보여 준다.

```json
{ "exported_at": "2026-12-10T09:00:00Z", "items": 12, "prices": 340, "purchases": 9 }
```

### 6.3 되돌리기

`POST /api/backup/restore`

본문은 백업 파일의 내용 그대로다. 지금 있는 상품, 가격 기록, 결제 기록을 모두 지우고 파일의 내용으로 바꾼 뒤, [확인](#62-백업-파일-확인)과 같은 모양으로 넣은 수를 돌려준다. 되돌릴 수 없다.

- 검증에 걸리면 아무것도 바꾸지 않는다. 바꾸는 일은 한 번에 되거나 전혀 안 된다
- 상품의 `id`는 새로 붙고 앞의 것과 같을 수도 다를 수도 있다. 화면은 되돌린 뒤 목록과 통계를 다시 읽는다
- 샵에 보낸 요청 기록, 수집 중지 상태, 설정은 지금 PC의 것을 그대로 둔다
- 샵에는 요청을 보내지 않는다. 되돌린 상품은 `last_attempt_at`이 오늘이 아니면 다음 수집 때 수집한다

검증하는 것은 다음과 같다. 하나라도 어긋나면 `invalid_backup`이다.

| 대상 | 규칙 |
| --- | --- |
| 파일 | JSON 객체, `app`이 `FigureVault`, `format`이 1 이상의 정수, `version`이 32자 이하의 문자열, 본문 20MB(20×1024×1024바이트) 이하 |
| `items` | 2,000개 이하, `product_no`가 서로 다름, `tracking`이 `true`인 것이 50개 이하 |
| `product_no` | 1 이상 2,147,483,647 이하의 정수 |
| `name` | 앞뒤 공백을 뺀 1~200자. 저장할 수 없는 글자(짝 없는 대리 문자)가 있으면 거절 |
| `image_url` | 문자열 또는 `null`. `https`이고 매니아하우스 도메인이 아니면 거절하지 않고 `null`로 넣는다 |
| `status` | `wishlist`, `reserved`, `owned` 중 하나 |
| `tracking` | 불리언 |
| `quantity` | 1 이상 99 이하의 정수 |
| `consecutive_failures` | 0 이상 1,000,000 이하의 정수 |
| 시각 | `2026-11-30T04:00:12Z` 형식이고 숫자는 0~9만. `created_at`은 꼭 있어야 하고 나머지는 `null`일 수 있다 |
| `prices` | 상품마다 5,000건 이하. `price`는 1 이상 1,000만 이하의 정수, `sold_out`은 불리언 |
| `purchases` | 상품마다 50건 이하. `amount`는 0 이상 1억 이하의 정수, `date`는 2000-01-01부터 이 PC의 내일까지(시간대가 앞선 PC에서 오늘 적은 결제를 받아 주려는 하루의 여유) |

- `format`이 이 버전이 아는 값(1)보다 크면 `backup_too_new`다
- 본문이 20MB를 넘으면 `backup_too_large`다
- 모르는 속성이 더 들어 있으면 거절한다
- `prices`가 시각 순서로 적혀 있지 않아도 시각이 이른 것부터 넣는다

## 7. 오류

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
| `item_not_found` | 404 | 수정·삭제·상세 조회하려는 상품이 없음 | 상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요. |
| `purchase_not_found` | 404 | 지우려는 결제 기록이 그 상품에 없음 | 결제 기록을 찾을 수 없습니다. 화면을 새로 고쳐 주세요. |
| `purchase_limit` | 409 | 한 상품의 결제 기록이 50건 | 결제 기록은 상품마다 50건까지 적을 수 있습니다. |
| `daily_limit` | 429 | 오늘 요청 상한(100회)에 도달 | 오늘 샵에 보낼 수 있는 요청을 모두 썼습니다. 내일 다시 시도해 주세요. |
| `shop_refused` | 503 | 샵이 요청을 거절했거나, 오늘 이미 거절을 받아 수집이 멈춤 | 샵이 요청을 거절해 오늘은 수집을 멈췄습니다. 내일 다시 시도해 주세요. |
| `collection_halted` | 503 | 샵이 3일 연속 거절해 수집이 중지된 상태에서 등록이나 검색을 함 | 샵이 3일 연속 요청을 거절해 수집을 중지했습니다. 통계 화면에서 다시 켤 수 있습니다. |
| `fetch_failed` | 502 | 샵에 연결하지 못했거나 예상하지 못한 응답 | 샵에서 상품 정보를 가져오지 못했습니다. 잠시 뒤 다시 시도해 주세요. |
| `parse_failed` | 502 | 상품 페이지에서 가격이나 품절 여부를 읽지 못함 | 상품 페이지에서 가격을 읽지 못했습니다. 샵 페이지 구조가 바뀌었을 수 있습니다. |
| `search_parse_failed` | 502 | 검색 결과 페이지를 읽지 못함 | 검색 결과를 읽지 못했습니다. 상품 주소를 붙여 넣어 등록해 주세요. |
| `invalid_backup` | 422 | 백업 파일의 형식이나 값이 맞지 않음 | 백업 파일을 읽지 못했습니다. FigureVault에서 받은 백업 파일인지 확인해 주세요. |
| `backup_too_new` | 422 | 더 새 버전이 만든 백업 파일 | 더 새 버전의 FigureVault에서 받은 백업 파일입니다. 프로그램을 새 버전으로 바꾼 뒤 다시 시도해 주세요. |
| `backup_too_large` | 413 | 백업 파일이 20MB를 넘음 | 백업 파일이 너무 큽니다. |
| `not_available` | 409 | 지금 실행 방식에서 쓸 수 없는 설정을 바꾸려 함 | 지금 실행 방식에서는 쓸 수 없는 설정입니다. |
| `validation_error` | 422 | 요청 본문의 형식이나 값의 범위가 맞지 않음. 본문을 글자로 읽지 못한 경우도 같다 | 입력한 값을 확인해 주세요. |
| `forbidden` | 403 | `Host` 또는 `Origin` 검사에 걸림 | 허용되지 않은 요청입니다. |
| `not_found` | 404 | 없는 API 주소 | 요청한 주소를 찾을 수 없습니다. |
| `method_not_allowed` | 405 | 그 주소가 받지 않는 요청 방식 | 허용되지 않은 요청 방식입니다. |
| `internal_error` | 500 | 서버 안의 예상하지 못한 오류 | 처리 중 문제가 생겼습니다. 다시 시도해 주세요. |

오류 응답에는 내부 경로나 스택 정보를 넣지 않는다.
