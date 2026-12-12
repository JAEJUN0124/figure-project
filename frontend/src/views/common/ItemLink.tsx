import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { itemPath } from '../../models/route';
import { isPlainClick } from './linkClick';

interface Props extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href' | 'onClick'> {
  itemId: number;
  /** 그냥 눌렀을 때 상세 화면으로 옮긴다. 돌아왔을 때 초점을 돌려놓을 수 있게 누른 링크를 함께 준다. */
  onOpen: (itemId: number, link: HTMLElement) => void;
  children: ReactNode;
}

/**
 * 상품의 상세 화면으로 가는 링크. 그냥 누르면 화면만 바꾸고,
 * 새 탭으로 여는 누르기는 주소(`/items/<id>`)대로 브라우저가 연다.
 */
export function ItemLink({ itemId, onOpen, className, children, ...rest }: Props) {
  return (
    <a
      {...rest}
      className={className === undefined ? 'item-link' : `item-link ${className}`}
      href={itemPath(itemId)}
      onClick={(event) => {
        if (isPlainClick(event)) {
          event.preventDefault();
          onOpen(itemId, event.currentTarget);
        }
      }}
    >
      {children}
    </a>
  );
}
