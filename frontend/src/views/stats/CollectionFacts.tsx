import type { ReactNode } from 'react';
import type { Stats } from '../../models/types';
import { formatExactTime, formatRelativeTime } from '../common/format';

interface Props {
  /** 아직 모르면 null. 그동안은 값 자리에 회색 표시를 둔다. */
  collection: Stats['collection'] | null;
  now: number;
}

const TITLE_ID = 'collection-title';

function Fact({ label, alert, children }: { label: string; alert?: boolean; children: ReactNode }) {
  return (
    <div className={alert ? 'fact fact--alert' : 'fact'}>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const pending = <span className="skeleton-bar fact__skeleton" aria-hidden="true" />;

/** 수집 구역: 추적 수, 오늘 샵에 보낸 요청 수, 마지막 수집 시각. */
export function CollectionFacts({ collection, now }: Props) {
  let lastFetched: ReactNode = pending;
  if (collection !== null) {
    const iso = collection.last_fetched_at;
    const relative = iso === null ? null : formatRelativeTime(iso, now);
    lastFetched =
      iso === null || relative === null ? (
        '없음'
      ) : (
        <time dateTime={iso} title={formatExactTime(iso) ?? undefined}>
          {relative}
        </time>
      );
  }

  return (
    <section className="stats-section" aria-labelledby={TITLE_ID}>
      <h2 id={TITLE_ID} className="stats-section__title">
        수집
      </h2>
      <dl className="facts">
        <Fact label="추적">
          {collection === null ? pending : `${collection.tracked_count}/${collection.tracked_limit}`}
        </Fact>
        <Fact label="오늘 요청">
          {collection === null
            ? pending
            : `${collection.requests_today}/${collection.daily_limit}`}
        </Fact>
        <Fact label="마지막 수집">{lastFetched}</Fact>
        {collection?.paused_today === true && (
          <Fact label="오늘 수집" alert>
            중지
          </Fact>
        )}
      </dl>
    </section>
  );
}
