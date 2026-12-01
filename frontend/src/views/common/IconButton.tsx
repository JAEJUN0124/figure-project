import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode, Ref } from 'react';

interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label' | 'title' | 'className'> {
  /** 버튼의 이름. 화면에 글자가 없으므로 반드시 준다. 마우스를 올리면 같은 이름이 뜬다. */
  label: string;
  /** 아이콘을 본문 글자색으로 진하게 그린다. */
  strong?: boolean;
  ref?: Ref<HTMLButtonElement>;
  children: ReactNode;
}

/** 아이콘만 있는 버튼. 누르는 자리는 44px이다. */
export function IconButton({
  label,
  strong = false,
  type = 'button',
  children,
  ...rest
}: IconButtonProps) {
  return (
    <button
      {...rest}
      className={strong ? 'icon-button icon-button--strong' : 'icon-button'}
      type={type}
      aria-label={label}
      title={label}
    >
      {children}
    </button>
  );
}

interface IconLinkProps
  extends Omit<
    AnchorHTMLAttributes<HTMLAnchorElement>,
    'aria-label' | 'title' | 'className' | 'target' | 'rel'
  > {
  label: string;
  href: string;
  children: ReactNode;
}

/** 아이콘만 있는 바깥 링크. 새 탭으로 연다. */
export function IconLink({ label, children, ...rest }: IconLinkProps) {
  return (
    <a
      {...rest}
      className="icon-button"
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${label} (새 탭)`}
      title={label}
    >
      {children}
    </a>
  );
}
