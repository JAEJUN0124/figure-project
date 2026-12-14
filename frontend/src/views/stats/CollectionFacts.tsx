import { useRef, type ReactNode } from 'react';
import type { SettingsControl } from '../../controllers/useSettings';
import type { CollectorResume } from '../../controllers/useStatsScreen';
import { SETTING_LABELS } from '../../models/labels';
import type { SettingKey, Stats } from '../../models/types';
import { FetchedTime } from '../common/FetchedTime';
import { focusIfLostSoon } from '../common/focus';
import { formatAttention } from '../common/format';
import { Switch } from '../common/Switch';

interface Props {
  /** 아직 모르면 null. 그동안은 값 자리에 회색 표시를 둔다. */
  collection: Stats['collection'] | null;
  now: number;
  /** 수집 중지를 푸는 동작. */
  resume: CollectorResume;
  /** 스위치 둘(시작할 때 실행, 변동 알림). 쓸 수 없는 설정의 칸은 그리지 않는다. */
  settings: SettingsControl;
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

const SETTING_KEYS: readonly SettingKey[] = ['autostart', 'notify'];

/**
 * 수집 구역: 추적 수, 오늘 샵에 보낸 요청 수, 마지막 수집 시각.
 * 수집이 멈췄거나 살펴볼 상품이 있으면 빨간 칸을 더하고, 3일 연속 거절로 중지됐으면 푸는 버튼을 둔다.
 * Windows용 실행 파일로 띄웠을 때는 자동 실행과 변동 알림의 스위치 칸이 더 놓인다.
 */
export function CollectionFacts({ collection, now, resume, settings }: Props) {
  const titleRef = useRef<HTMLHeadingElement>(null);
  const attention =
    collection === null ? null : formatAttention(collection.stale_count, collection.failed_count);

  const handleResume = async () => {
    const resumed = await resume.run();
    if (resumed) {
      // 풀리면 버튼이 사라진다. 초점을 잃었으면 구역 제목으로 옮긴다.
      focusIfLostSoon(() => titleRef.current);
    }
  };

  return (
    <section className="stats-section" aria-labelledby={TITLE_ID}>
      <h2 ref={titleRef} id={TITLE_ID} className="stats-section__title" tabIndex={-1}>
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
        <Fact label="마지막 수집">
          {collection === null ? (
            pending
          ) : (
            <FetchedTime iso={collection.last_fetched_at} now={now} fallback="없음" />
          )}
        </Fact>
        {/* 3일 연속 거절로 걸린 중지가 오늘의 중지보다 먼저다. */}
        {collection?.halted === true ? (
          <Fact label="수집" alert>
            중지
          </Fact>
        ) : (
          collection?.paused_today === true && (
            <Fact label="오늘 수집" alert>
              중지
            </Fact>
          )
        )}
        {attention !== null && (
          <Fact label="확인 필요" alert>
            {attention}
          </Fact>
        )}
        {SETTING_KEYS.map((key) => {
          const value = settings.values?.[key];
          // 아직 모르거나 지금 실행 방식에서 쓸 수 없는 설정(null)의 칸은 그리지 않는다.
          if (value === undefined || value === null) {
            return null;
          }
          return (
            <div key={key} className="fact fact--switch">
              <dt>{SETTING_LABELS[key]}</dt>
              <dd>
                <Switch
                  checked={value}
                  label={SETTING_LABELS[key]}
                  hint={SETTING_LABELS[key]}
                  onChange={(checked) => settings.set(key, checked)}
                />
              </dd>
            </div>
          );
        })}
      </dl>
      {settings.error !== null && (
        <p className="facts__error" role="alert">
          {settings.error}
        </p>
      )}
      {collection?.halted === true && (
        <div className="resume">
          <button
            className="button-dark"
            type="button"
            disabled={resume.busy}
            onClick={handleResume}
          >
            {resume.busy ? '켜는 중' : '다시 켜기'}
          </button>
          {resume.error !== null && (
            <p className="resume__error" role="alert">
              {resume.error}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
