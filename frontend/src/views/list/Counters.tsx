import type { TrackedCount } from '../../controllers/useItemList';
import type { CollectorStatus } from '../../models/types';

interface Props {
  /** 추적 중인 상품 수와 한도. 아직 모르면 null. */
  tracked: TrackedCount | null;
  /** 오늘 샵에 보낸 요청 수. 아직 모르면 null. */
  collector: CollectorStatus | null;
}

/** 상단 띠 오른쪽의 추적 수와 오늘 요청 수. 아직 모르는 값은 보여 주지 않는다. */
export function Counters({ tracked, collector }: Props) {
  if (tracked === null && collector === null) {
    return null;
  }
  return (
    <p className="counters">
      {tracked !== null && (
        <span>
          추적 {tracked.count}/{tracked.limit}
        </span>
      )}
      {collector !== null &&
        (collector.paused_today ? (
          <span className="counters__alert">오늘 수집 중지</span>
        ) : (
          <span>
            <span className="visually-hidden">오늘 </span>
            요청 {collector.requests_today}/{collector.daily_limit}
          </span>
        ))}
    </p>
  );
}
