import type { ReactNode } from 'react';

interface Props {
  /** 상단 띠 첫 줄의 오른쪽에 놓는 것. */
  topRight?: ReactNode;
  /** 상단 띠에서 첫 줄 아래에 놓는 것. 그 화면의 가장 중요한 내용이 온다. */
  band?: ReactNode;
  /** 흰 본문. */
  children: ReactNode;
}

/** 모든 화면의 틀: 도구 이름이 있는 검은 상단 띠와 흰 본문. */
export function PageShell({ topRight, band, children }: Props) {
  return (
    <>
      <header className="band">
        <div className="band__inner">
          <div className="band__top">
            <h1 className="brand">FigureVault</h1>
            {topRight}
          </div>
          {band}
        </div>
      </header>
      <main className="body">
        <div className="body__inner">{children}</div>
      </main>
    </>
  );
}
