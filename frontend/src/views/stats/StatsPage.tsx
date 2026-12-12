import { useStatsScreen } from '../../controllers/useStatsScreen';
import { PageShell } from '../common/PageShell';
import { CollectionFacts } from './CollectionFacts';
import { PriceChanges } from './PriceChanges';
import { WantedTotal } from './WantedTotal';

interface Props {
  /** 가격 변동 구역의 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpenItem: (itemId: number) => void;
}

/**
 * 통계 화면 (docs/screens.md 4장): 등록한 상품을 합쳐서 보여 준다.
 * 살 것의 합계, 가격 변동, 수집 현황이 있고, 월별 지출은 뒤 단계에서 더한다.
 */
export function StatsPage({ onOpenItem }: Props) {
  const { load, changes, resume, notice, now, reload } = useStatsScreen();
  const stats = load.phase === 'ready' ? load.stats : null;
  const loading = load.phase === 'loading';

  return (
    <PageShell band={<WantedTotal stats={stats} loading={loading} />}>
      {load.phase === 'failed' ? (
        <div className="load-failed">
          <p className="load-failed__text" role="alert">
            통계를 불러오지 못했습니다
          </p>
          <button className="button-dark" type="button" onClick={reload}>
            다시 불러오기
          </button>
        </div>
      ) : (
        <div className="stats-sections">
          <PriceChanges changes={changes} loading={loading} now={now} onOpenItem={onOpenItem} />
          <CollectionFacts collection={stats?.collection ?? null} now={now} resume={resume} />
        </div>
      )}
      {loading && (
        <p className="visually-hidden" role="status">
          통계를 불러오는 중입니다.
        </p>
      )}
      <p className="visually-hidden" role="status" aria-live="polite">
        {notice}
      </p>
    </PageShell>
  );
}
