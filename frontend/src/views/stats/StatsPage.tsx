import { useStatsScreen } from '../../controllers/useStatsScreen';
import { LiveNotice } from '../common/LiveNotice';
import { PageShell } from '../common/PageShell';
import { BackupSection } from './BackupSection';
import { CollectionFacts } from './CollectionFacts';
import { MonthlySpending } from './MonthlySpending';
import { OwnedTotal } from './OwnedTotal';
import { PriceChanges } from './PriceChanges';
import { WantedTotal } from './WantedTotal';

interface Props {
  /** 통계가 지금 보이는 화면인지. 한 번 연 뒤로는 다른 화면을 보는 동안에도 남아 있다. */
  shown: boolean;
  /** 가격 변동 구역의 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpenItem: (itemId: number, link: HTMLElement) => void;
  /** 백업에서 되돌려 기록이 통째로 바뀌었을 때 알린다. */
  onRestored: () => void;
}

/**
 * 통계 화면 (docs/screens.md 4장): 등록한 상품을 합쳐서 보여 준다.
 * 상단 띠에 살 것과 산 것의 합계를 나란히 두고, 본문에 가격 변동, 월별 지출, 수집 현황과 설정, 백업을 둔다.
 */
export function StatsPage({ shown, onOpenItem, onRestored }: Props) {
  const { load, changes, spending, resume, settings, backup, notice, now, reload } =
    useStatsScreen({ shown, onRestored });
  const stats = load.phase === 'ready' ? load.stats : null;
  const loading = load.phase === 'loading';
  const failed = load.phase === 'failed';

  return (
    <PageShell
      band={
        <div className="heroes">
          <WantedTotal stats={stats} loading={loading} />
          <OwnedTotal owned={stats?.owned ?? null} loading={loading} />
        </div>
      }
    >
      {failed && (
        <div className="load-failed">
          <p className="load-failed__text" role="alert">
            통계를 불러오지 못했습니다
          </p>
          <button className="button-dark" type="button" onClick={reload}>
            다시 불러오기
          </button>
        </div>
      )}
      <div className="stats-sections">
        {!failed && (
          <>
            <PriceChanges changes={changes} loading={loading} now={now} onOpenItem={onOpenItem} />
            <MonthlySpending spending={spending} loading={loading} />
            <CollectionFacts
              collection={stats?.collection ?? null}
              now={now}
              resume={resume}
              settings={settings}
            />
          </>
        )}
        {/* 통계를 불러오지 못해도 백업은 받고 되돌릴 수 있다. 늘 같은 자리에 두어 진행 중인 되돌리기가 끊기지 않는다. */}
        <BackupSection backup={backup} />
      </div>
      {loading && (
        <p className="visually-hidden" role="status">
          통계를 불러오는 중입니다.
        </p>
      )}
      <LiveNotice notice={notice} />
    </PageShell>
  );
}
