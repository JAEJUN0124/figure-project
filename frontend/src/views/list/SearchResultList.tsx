import { useRef } from 'react';
import type { SearchHit, SearchResults } from '../../models/types';
import { formatAmount, formatResultCount } from '../common/format';
import { Thumbnail } from '../common/Thumbnail';

interface Props {
  search: SearchResults;
  /** 등록 중인 상품의 번호. */
  addingNo: number | null;
  /** 다른 요청이 진행 중이라 등록을 누를 수 없는 동안. */
  locked: boolean;
  onAdd: (hit: SearchHit) => Promise<boolean>;
  onClose: () => void;
}

/**
 * 샵 검색 결과: 검은 띠 안에서 입력칸 아래에 펼쳐진다 (docs/screens.md 2.2).
 * 결과에 보이는 가격은 참고용이고, 기록하는 가격은 등록할 때 상품 페이지에서 읽는다.
 */
export function SearchResultList({ search, addingNo, locked, onAdd, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);

  const handleAdd = async (hit: SearchHit) => {
    if (locked) {
      return;
    }
    const added = await onAdd(hit);
    if (added) {
      // 등록한 줄의 버튼은 `등록됨` 글자로 바뀌어 사라진다. 초점을 잃었으면 닫기 버튼으로 옮긴다.
      requestAnimationFrame(() => {
        const active = document.activeElement;
        if (active === null || active === document.body) {
          closeRef.current?.focus();
        }
      });
    }
  };

  return (
    <section className="search" aria-label="검색 결과">
      <div className="search__head">
        <p className="search__count">{formatResultCount(search.total, search.results.length)}</p>
        <button ref={closeRef} className="search__close" type="button" onClick={onClose}>
          닫기
        </button>
      </div>
      <ul className="search__list scroll-on-black" role="list">
        {search.results.map((hit) => (
          <li
            key={hit.product_no}
            className={hit.registered ? 'search__row is-registered' : 'search__row'}
          >
            <Thumbnail url={hit.image_url} size={48} />
            <div className="search__text">
              <span className="search__name" title={hit.name}>
                {hit.name}
              </span>
              {hit.price !== null && (
                <span className="search__price">{formatAmount(hit.price)}원</span>
              )}
            </div>
            {hit.registered ? (
              <span className="search__done">등록됨</span>
            ) : (
              // 누른 뒤에도 초점이 남도록 disabled 대신 aria-disabled를 쓴다.
              <button
                className="search__add"
                type="button"
                aria-disabled={locked}
                aria-label={`${hit.name} 등록`}
                onClick={() => handleAdd(hit)}
              >
                {addingNo === hit.product_no ? '가져오는 중' : '등록'}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
