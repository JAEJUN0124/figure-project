// 목록 자리에 놓이는 상태들 (docs/screens.md 2.5).

const SKELETON_ROWS = [0, 1, 2];

/** 목록을 불러오는 중: 실제 줄과 같은 자리를 차지하는 회색 표시. */
export function ListSkeleton() {
  return (
    <div className="rows" role="status">
      <span className="visually-hidden">목록을 불러오는 중입니다.</span>
      {SKELETON_ROWS.map((row) => (
        <div key={row} className="skeleton-row" aria-hidden="true">
          <span className="thumb" />
          <span className="skeleton-row__lines">
            <span className="skeleton-bar skeleton-bar--name" />
            <span className="skeleton-bar skeleton-bar--sub" />
          </span>
          <span className="skeleton-bar skeleton-bar--price" />
        </div>
      ))}
    </div>
  );
}

/** 등록한 상품이 없음. */
export function EmptyList() {
  return <p className="quiet">등록한 상품이 없습니다</p>;
}

/** 고른 상태에 상품이 없음. */
export function EmptyFilter() {
  return <p className="quiet">이 상태의 상품이 없습니다</p>;
}

/** 찾는 말에 맞는 상품이 없음. 글자를 치는 동안 바뀌는 것이라 화면 읽기 프로그램에도 알린다. */
export function NothingFound() {
  return (
    <p className="quiet" role="status">
      찾는 상품이 없습니다
    </p>
  );
}

/** 목록을 불러오지 못함. */
export function ListLoadFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="load-failed">
      <p className="load-failed__text" role="alert">
        목록을 불러오지 못했습니다
      </p>
      <button className="button-dark" type="button" onClick={onRetry}>
        다시 불러오기
      </button>
    </div>
  );
}
