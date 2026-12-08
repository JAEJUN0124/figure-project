# FigureVault

[![CI](https://github.com/JAEJUN0124/figure-project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JAEJUN0124/figure-project/actions/workflows/ci.yml)

사고 싶은 피규어를 등록해 두고 가격과 품절 여부를 지켜보는 개인용 도구다. 매니아하우스 한 곳의 상품을 다루고, 내 PC에서만 돌며, 기록도 내 PC에만 남는다.

상품 이름으로 찾거나 상품 주소를 붙여 넣으면 등록된다. 등록한 상품은 위시리스트·예약·보유로 나눠 보고, 통계 화면에서 살 것의 합계를 본다.

## 화면

화면은 목록과 통계 두 개이고, 아래에 떠 있는 토글로 오간다. 화면 속 상품과 가격은 지어낸 예시다. 목록 화면 말고는 접어 두었으니 제목을 눌러 펼친다.

목록 화면에서는 상품을 찾아 등록하고, 등록한 상품의 상태와 추적 여부, 마지막으로 읽은 가격을 본다.

![목록 화면](docs/images/list.png)

<details>
<summary>통계 화면</summary>

통계 화면에서는 살 것의 합계와 수집 현황을 본다.

![통계 화면](docs/images/stats.png)

</details>

### 앞으로 더할 화면

아래 두 장은 아직 구현하지 않은 화면의 목업이다. 구현하면서 달라질 수 있다.

<details>
<summary>상세 화면 목업 (단계 2)</summary>

단계 2에서 상품마다 상세 화면을 더하고, 수집한 가격을 그래프로 보여 준다.

![상세 화면 목업](docs/images/planned-detail.png)

</details>

<details>
<summary>통계 화면 목업 (단계 2·3)</summary>

통계 화면에는 단계 2에서 가격 변동을, 단계 3에서 산 것과 월별 지출을 더한다.

![통계 화면 목업](docs/images/planned-stats.png)

</details>

## 지금 되는 것과 앞으로 할 것

| 단계 | 기능 | 상태 |
| --- | --- | --- |
| 1 | 이름 검색이나 상품 주소로 등록, 위시리스트·예약·보유 관리, 살 것 합계 통계 | 완료 |
| 2 | 하루 한 번 가격·품절 수집, 가격 그래프와 최저가 | 예정 |
| 3 | 구매 기록, 총 구매금액과 월별 지출 | 예정 |
| 4 | 설치 없이 쓰는 실행 파일 (Windows, macOS) | 예정 |

지금은 등록할 때 읽은 가격만 기록된다. 가격을 매일 수집하는 것은 단계 2부터다.

## 하지 않는 것

- 여러 쇼핑몰의 가격 비교와 일본 샵 가격
- 샵의 전체 상품 목록. 내가 등록한 상품만 다룬다
- 중고 시세와 보유품의 평가금액
- 여러 사람이 함께 쓰는 공개 서비스. 데이터를 모으는 서버가 없다

이유는 [기획서 2.2](docs/spec.md#22-하지-않는-것)에 있다.

## 샵에 보내는 요청

샵의 페이지를 직접 읽어 오는 도구라서, 샵에 부담이 되지 않도록 요청을 코드에서 제한한다.

| 항목 | 기준 |
| --- | --- |
| 추적 상품 | 최대 50개, 상품당 하루 1회 |
| 하루 요청 | 검색과 등록을 합쳐 100회까지 |
| 요청 간격 | 자동 수집은 10초 이상, 직접 누른 검색·등록은 1초 이상 |

- 도구 이름을 밝힌 User-Agent를 쓴다. 브라우저로 위장하지 않고, 로그인·프록시·동시 요청을 쓰지 않는다
- 샵이 요청을 거절하면(403, 429, 503) 그날은 멈춘다. 3일 연속이면 사용자가 풀 때까지 수집을 중지한다
- 차단을 우회하는 수단은 넣지 않는다
- 수집한 가격과 상품 정보는 본인만 쓴다. 공개하거나 영리 목적으로 쓰지 않는다

자세한 규칙과 근거는 [기획서 5장](docs/spec.md#5-수집-방식)에 있다.

## 실행 방법

아직 실행 파일을 배포하지 않아 소스에서 실행한다. Python 3.11 이상과 Node가 필요하다. 저장소 폴더에서 차례로 실행한다.

```bash
# 화면 빌드 (결과가 backend/figurevault/static 에 놓인다)
cd frontend
npm ci
npm run build

# 서버 실행 (http://127.0.0.1:47800 이 브라우저로 열린다)
cd ../backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock -e .
.venv/Scripts/python -m figurevault
```

- macOS에서는 `.venv/Scripts/python` 대신 `.venv/bin/python`을 쓴다
- 서버는 `127.0.0.1`에서만 뜬다. 같은 네트워크의 다른 기기에서는 접속할 수 없다
- 기록은 저장소 폴더가 아니라 사용자 데이터 폴더에 저장된다. Windows는 `%APPDATA%\FigureVault\`, macOS는 `~/Library/Application Support/FigureVault/`다
- 기록을 다른 폴더에 두고 시험하려면 환경 변수 `FIGUREVAULT_DATA_DIR`에 폴더를 지정한다
- 테스트와 린트는 `backend`에서 `python -m pytest`, `python -m ruff check .`로 실행한다
- 푸시할 때마다 GitHub Actions가 같은 검사와 화면 빌드, 의존성 취약점 점검을 돌린다

## 구성

프로그램 하나가 화면(React), API(FastAPI), 수집 작업을 모두 맡고, 데이터는 SQLite 파일 하나에 저장한다. 샵으로 나가는 요청은 수집기 한 곳만 보내며, 위의 간격과 상한을 거기서 강제한다.

구성도와 코드 구조는 [기획서 6장](docs/spec.md#6-시스템-구성)에 있다.

## 문서

| 문서 | 내용 |
| --- | --- |
| [기획서](docs/spec.md) | 범위, 기능 요구사항, 수집 규칙, 보안 설계, 로드맵 |
| [화면 설계](docs/screens.md) | 화면 구성과 화면별 동작 |
| [API 정의](docs/api.md) | 화면과 서버가 주고받는 내용 |
| [데이터 확보 방안 조사](research/data-sources/report.md) | 대상을 샵 한 곳으로 줄인 근거 |
| [단계 1 구현 계획](tasks/plan.md) | 단계 1의 작업과 확인 기록 |

이 프로젝트는 매니아하우스와 제휴 관계가 없다.
