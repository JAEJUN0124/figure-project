import { useState } from 'react';

interface Props {
  /** 샵의 원본 이미지 주소. 없으면 null. */
  url: string | null;
  /** 한 변의 길이(px). 목록은 64, 검색 결과는 48이다. 실제 크기는 스타일이 정한다. */
  size?: number;
}

/**
 * 상품 이미지. 이미지가 없거나 불러오지 못하면 회색 자리만 남긴다.
 * 상품명이 바로 옆에 있으므로 대체 문구는 비워 둔다.
 */
export function Thumbnail({ url, size = 64 }: Props) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const showImage = url !== null && url !== failedUrl;

  return (
    <span className="thumb">
      {showImage && (
        <img
          className="thumb__image"
          src={url}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setFailedUrl(url)}
        />
      )}
    </span>
  );
}
