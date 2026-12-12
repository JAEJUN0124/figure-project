import { useLayoutEffect, useRef, useState, type RefObject } from 'react';

/**
 * 요소의 너비(px)를 재고, 바뀔 때마다 다시 잰다. 아직 재지 못했으면 null.
 * 그래프처럼 놓인 자리의 너비에 맞춰 모양을 계산하는 곳에서 쓴다.
 */
export function useElementWidth<T extends HTMLElement>(): [RefObject<T | null>, number | null] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState<number | null>(null);

  useLayoutEffect(() => {
    const element = ref.current;
    if (element === null) {
      return;
    }
    const measure = () => setWidth(element.clientWidth);
    // 처음 그리기 전에 한 번 재서, 너비를 모르는 채로 화면에 보이지 않게 한다.
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return [ref, width];
}
