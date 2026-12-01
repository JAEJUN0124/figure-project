import { useStatsScreen } from '../../controllers/useStatsScreen';
import { PageShell } from '../common/PageShell';
import { CollectionFacts } from './CollectionFacts';
import { WantedTotal } from './WantedTotal';

/**
 * 통계 화면 (docs/screens.md 4장): 등록한 상품을 합쳐서 보여 준다.
 * 지금은 살 것의 합계와 수집 현황만 있고, 가격 변동과 월별 지출은 뒤 단계에서 더한다.
 */
export function StatsPage() {
  const { load, now, reload } = useStatsScreen();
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
        <CollectionFacts collection={stats?.collection ?? null} now={now} />
      )}
      {loading && (
        <p className="visually-hidden" role="status">
          통계를 불러오는 중입니다.
        </p>
      )}
    </PageShell>
  );
}
