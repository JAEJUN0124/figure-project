import { formatExactTime, formatRelativeTime } from './format';

interface Props {
  /** 마지막으로 수집에 성공한 시각. 없으면 null. */
  iso: string | null;
  /** 상대 시각 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 수집한 적이 없을 때 적는 말. */
  fallback: string;
  /** 앞에 이름표가 없는 자리에서는 화면 읽기 프로그램에 `마지막 수집`을 붙여 읽힌다. */
  spoken?: boolean;
}

/** 마지막 수집 시각을 `3시간 전`처럼 적는다. 마우스를 올리면 정확한 시각이 뜬다. */
export function FetchedTime({ iso, now, fallback, spoken = false }: Props) {
  const relative = iso === null ? null : formatRelativeTime(iso, now);
  if (iso === null || relative === null) {
    return <>{fallback}</>;
  }
  return (
    <time dateTime={iso} title={formatExactTime(iso) ?? undefined}>
      {spoken && <span className="visually-hidden">마지막 수집 </span>}
      {relative}
    </time>
  );
}
