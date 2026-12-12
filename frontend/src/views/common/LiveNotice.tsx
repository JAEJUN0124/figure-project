import type { Notice } from '../../controllers/useNotice';

interface Props {
  notice: Notice;
}

/**
 * 방금 끝난 동작의 결과를 화면 읽기 프로그램에 알린다. 화면에는 보이지 않는다.
 * 같은 문장을 거듭 알려도 읽히도록, 알릴 때마다 안쪽 요소를 새것으로 바꿔 넣는다.
 * 글자가 그대로면 바뀐 것이 없다고 보고 읽지 않기 때문이다.
 */
export function LiveNotice({ notice }: Props) {
  return (
    <p className="visually-hidden" role="status" aria-live="polite">
      <span key={notice.seq}>{notice.text}</span>
    </p>
  );
}
