import type { KeyboardEvent } from 'react';
import { LIST_SORTS, type ListSort } from '../../models/itemList';
import { SelectMenu } from '../common/SelectMenu';

interface Props {
  /** 목록 안에서 찾는 말. */
  find: string;
  sort: ListSort;
  onFind: (find: string) => void;
  onSort: (sort: ListSort) => void;
}

const FIND_LABEL = '목록에서 찾기';

const SORT_LABELS: Record<ListSort, string> = {
  recent: '최근 등록',
  name: '이름',
  price_high: '높은 가격',
  price_low: '낮은 가격',
  drop: '많이 내림',
};

const SORT_OPTIONS = LIST_SORTS.map((value) => ({ value, label: SORT_LABELS[value] }));

/**
 * 상태 고르기 줄의 오른쪽 끝에 놓는 찾기 입력칸과 정렬 메뉴 (docs/screens.md 2.3).
 * 찾기는 글자를 칠 때마다 이미 등록한 상품의 이름으로 거른다. 샵에는 요청을 보내지 않는다.
 */
export function ListTools({ find, sort, onFind, onSort }: Props) {
  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    // Esc로 찾는 말을 지운다. 지울 것이 없으면 그대로 둔다.
    if (event.key === 'Escape' && find !== '') {
      event.preventDefault();
      onFind('');
    }
  };

  return (
    <div className="list-tools__end">
      <div className="find">
        <input
          className="find__input"
          type="text"
          aria-label={FIND_LABEL}
          placeholder={FIND_LABEL}
          value={find}
          onChange={(event) => onFind(event.target.value)}
          onKeyDown={handleKeyDown}
          autoComplete="off"
          spellCheck={false}
          enterKeyHint="search"
        />
      </div>
      <SelectMenu label="정렬" options={SORT_OPTIONS} value={sort} align="end" onChange={onSort} />
    </div>
  );
}
