export interface TextFilterOption<T extends string> {
  value: T;
  label: string;
  /** 이름 옆에 붙이는 수. 아직 모르면 null. */
  count?: number | null;
}

interface Props<T extends string> {
  /** 이 줄이 고르는 것의 이름. 예: 상태 */
  label: string;
  /** 버튼 id의 앞부분. 화면에서 초점을 옮길 때 쓴다. */
  idPrefix: string;
  options: readonly TextFilterOption<T>[];
  value: T;
  /** 놓이는 자리에 따라 더하는 클래스. */
  className?: string;
  onChange: (value: T) => void;
}

export function textFilterId(idPrefix: string, value: string): string {
  return `${idPrefix}-${value}`;
}

/** 글자로만 된 고르기 줄. 고른 항목은 굵기와 색으로만 구분한다. */
export function TextFilters<T extends string>({
  label,
  idPrefix,
  options,
  value,
  className,
  onChange,
}: Props<T>) {
  return (
    <div
      className={className === undefined ? 'text-filters' : `text-filters ${className}`}
      role="group"
      aria-label={label}
    >
      {options.map((option) => {
        const hasCount = option.count !== undefined && option.count !== null;
        return (
          <button
            key={option.value}
            id={textFilterId(idPrefix, option.value)}
            className="text-filters__item"
            type="button"
            aria-pressed={option.value === value}
            data-text={hasCount ? `${option.label} ${option.count}` : option.label}
            onClick={() => onChange(option.value)}
          >
            <span>
              {option.label}
              {hasCount && (
                <>
                  {' '}
                  <span className="text-filters__count">{option.count}</span>
                </>
              )}
            </span>
          </button>
        );
      })}
    </div>
  );
}
