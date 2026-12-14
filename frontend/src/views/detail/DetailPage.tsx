import { useEffect, useRef } from 'react';
import { useItemDetail } from '../../controllers/useItemDetail';
import { documentTitle, STATUS_OPTIONS } from '../../models/labels';
import type { ChartPeriod } from '../../models/priceChart';
import { localDateString } from '../../models/purchase';
import type { DeletedItem } from '../../models/types';
import { focusIfLost } from '../common/focus';
import { LiveNotice } from '../common/LiveNotice';
import { PageShell } from '../common/PageShell';
import { SelectMenu } from '../common/SelectMenu';
import { TextFilters } from '../common/TextFilters';
import { TrackingSwitch } from '../common/TrackingSwitch';
import { DeleteItem } from './DeleteItem';
import { DetailBand, DetailBandSkeleton } from './DetailBand';
import { Payments } from './Payments';
import { PriceGraph } from './PriceGraph';
import { QuantityStepper } from './QuantityStepper';

interface Props {
  /** 보여 줄 상품의 번호(id). 주소 `/items/<id>`에서 온다. */
  itemId: number;
  /**
   * 다른 화면에서 옮겨 왔는지. 그때는 상품명으로 초점을 옮긴다.
   * 주소로 바로 열었거나 새로 고친 첫 화면에서는 초점을 건드리지 않는다.
   */
  moved: boolean;
  /** 상품을 지운 뒤에 부른다. 목록에서 그 줄을 빼고 화면을 목록으로 옮기는 데 쓴다. */
  onDeleted: (item: DeletedItem) => void;
}

const NAME_ID = 'detail-name';

const PERIOD_OPTIONS: readonly { value: ChartPeriod; label: string }[] = [
  { value: 'month', label: '1개월' },
  { value: 'quarter', label: '3개월' },
  { value: 'all', label: '전체' },
];

/**
 * 상세 화면 (docs/screens.md 3장): 상단 띠의 현재가, 기간 고르기, 수량·상태·추적, 가격 그래프.
 * 상태가 예약이나 보유이면 그래프 아래에 결제 기록을 놓고, 맨 아래에 삭제를 둔다.
 */
export function DetailPage({ itemId, moved, onDeleted }: Props) {
  const screen = useItemDetail(itemId);
  const { load, error } = screen;
  const detail = load.phase === 'ready' ? load.detail : null;
  const name = detail?.item.name ?? null;
  const nameRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    // 상품명을 알기 전에는 도구 이름만 적는다.
    document.title = documentTitle(name);
  }, [name]);

  // 화면을 옮겨 왔으면 초점도 옮긴다. 누른 상품명 링크는 숨은 화면에 남아 초점을 잃은 상태다.
  // 불러오는 동안 사용자가 다른 곳으로 옮겨 둔 초점은 빼앗지 않는다.
  const named = name !== null;
  useEffect(() => {
    if (moved && named) {
      focusIfLost(nameRef.current);
    }
  }, [moved, named]);

  let band = null;
  let body;
  if (detail !== null) {
    const { item, history, purchases } = detail;
    const handleDelete = async () => {
      if (await screen.remove()) {
        onDeleted({ id: item.id, name: item.name, productNo: item.product_no });
      }
    };
    band = (
      <DetailBand
        item={item}
        hasPurchases={purchases.length > 0}
        nameId={NAME_ID}
        nameRef={nameRef}
        now={screen.now}
        saving={screen.saving}
        error={error?.place === 'name' ? error.message : null}
        onRename={screen.rename}
        onDismissError={screen.clearError}
      />
    );
    body = (
      <>
        <div className="detail-head">
          <div
            className={screen.saving ? 'detail-controls is-saving' : 'detail-controls'}
            aria-busy={screen.saving}
          >
            <TextFilters
              label="기간"
              idPrefix="chart-period"
              options={PERIOD_OPTIONS}
              value={screen.period}
              onChange={screen.setPeriod}
            />
            <div className="detail-controls__item">
              <QuantityStepper quantity={item.quantity} onChange={screen.setQuantity} />
              <SelectMenu
                label="상태"
                options={STATUS_OPTIONS}
                value={item.status}
                describedBy={NAME_ID}
                onChange={screen.changeStatus}
              />
              <TrackingSwitch
                checked={item.tracking}
                label={`${item.name} 가격 추적`}
                onChange={screen.setTracking}
              />
            </div>
          </div>
          {error?.place === 'controls' && (
            <p className="detail-head__error" role="alert">
              {error.message}
            </p>
          )}
        </div>
        <PriceGraph history={history} period={screen.period} now={screen.now} />
        {/* 위시리스트로 바꾸면 기록은 남고 화면에서만 가려진다. */}
        {item.status !== 'wishlist' && (
          <Payments
            item={item}
            purchases={purchases}
            today={localDateString(screen.now)}
            saving={screen.saving}
            error={error?.place === 'purchase' ? error.message : null}
            errorField={error?.place === 'purchase' ? (error.field ?? null) : null}
            onAdd={screen.addPurchase}
            onRemove={screen.removePurchase}
            onDismissError={screen.clearError}
          />
        )}
        <DeleteItem
          saving={screen.saving}
          error={error?.place === 'delete' ? error.message : null}
          onDelete={handleDelete}
          onDismissError={screen.clearError}
        />
      </>
    );
  } else if (load.phase === 'loading') {
    band = <DetailBandSkeleton />;
    body = (
      <div className="detail-loading" role="status">
        <span className="visually-hidden">상품을 불러오는 중입니다.</span>
        <span className="detail-loading__controls" aria-hidden="true">
          <span className="skeleton-bar skeleton-bar--name" />
        </span>
        <span className="chart-skeleton" aria-hidden="true" />
      </div>
    );
  } else if (load.phase === 'missing') {
    body = (
      <p className="quiet" role="status">
        상품을 찾을 수 없습니다
      </p>
    );
  } else {
    body = (
      <div className="load-failed">
        <p className="load-failed__text" role="alert">
          상품을 불러오지 못했습니다
        </p>
        <button className="button-dark" type="button" onClick={screen.reload}>
          다시 불러오기
        </button>
      </div>
    );
  }

  return (
    <PageShell band={band}>
      {body}
      <LiveNotice notice={screen.notice} />
    </PageShell>
  );
}
