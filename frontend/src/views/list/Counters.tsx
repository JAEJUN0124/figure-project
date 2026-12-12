import type { TrackedCount } from '../../controllers/useItemList';
import type { CollectorStatus } from '../../models/types';

interface Props {
  /** 추적 중인 상품 수와 한도. 아직 모르면 null. */
  tracked: TrackedCount | null;
  /** 오늘 샵에 보낸 요청 수. 아직 모르면 null. */
  collector: CollectorStatus | null;
}

/** 수집이 멈춰 있으면 요청 수 대신 적는 말. 3일 연속 거절로 걸린 중지가 오늘의 중지보다 먼저다. */
function stoppedLabel(collector: CollectorStatus): string | null {
  if (collector.halted) {
    return '수집 중지';
  }
  return collector.paused_today ? '오늘 수집 중지' : null;
}

/** 상단 띠 오른쪽의 추적 수와 오늘 요청 수. 아직 모르는 값은 보여 주지 않는다. */
export function Counters({ tracked, collector }: Props) {
  if (tracked === null && collector === null) {
    return null;
  }
  const stopped = collector === null ? null : stoppedLabel(collector);
  return (
    <p className="counters">
      {tracked !== null && (
        <span>
          추적 {tracked.count}/{tracked.limit}
        </span>
      )}
      {collector !== null &&
        (stopped !== null ? (
          <span className="counters__alert">{stopped}</span>
        ) : (
          <span>
            <span className="visually-hidden">오늘 </span>
            요청 {collector.requests_today}/{collector.daily_limit}
          </span>
        ))}
    </p>
  );
}
