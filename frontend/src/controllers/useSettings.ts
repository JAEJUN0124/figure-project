import { useCallback, useEffect, useRef, useState } from 'react';
import { toErrorMessage } from '../models/apiError';
import { SETTING_LABELS } from '../models/labels';
import { fetchSettings, updateSettings } from '../models/settingsApi';
import type { SettingKey, Settings } from '../models/types';

export interface SettingsControl {
  /** 지금 설정. 아직 모르거나 읽지 못했으면 null이고, 그때는 스위치를 보여 주지 않는다. */
  values: Settings | null;
  /** 스위치 칸들 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 설정 하나를 켜거나 끈다. 서버 응답을 받은 뒤 반영된다. 성공하면 true. */
  set: (key: SettingKey, value: boolean) => Promise<boolean>;
  /** 조용히 다시 읽는다. 자동 실행은 Windows에 등록된 값이라 밖에서도 바뀔 수 있다. */
  refresh: () => void;
}

interface Options {
  /** 화면 읽기 프로그램에 알릴 결과 문장. */
  announce: (text: string) => void;
}

/**
 * 통계 화면 수집 구역의 스위치 둘(시작할 때 실행, 변동 알림)을 맡는다 (docs/api.md 5장).
 * Windows용 실행 파일로 띄웠을 때만 쓸 수 있고, 쓸 수 없는 설정은 서버가 null로 알려 준다.
 */
export function useSettings({ announce }: Options): SettingsControl {
  const [values, setValues] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  // 요청마다 순번을 매겨, 늦게 도착한 옛 응답이 새 값을 덮지 않게 한다. 바꾸는 요청도 순번을 올린다.
  const seq = useRef(0);
  const savingRef = useRef(false);

  const refresh = useCallback(() => {
    // 바꾸는 요청의 응답이 곧 새 값이다.
    if (savingRef.current) {
      return;
    }
    const current = ++seq.current;
    fetchSettings().then(
      (settings) => {
        if (current === seq.current) {
          setValues(settings);
        }
      },
      () => {
        // 읽지 못하면 앞의 값을 그대로 둔다. 처음부터 읽지 못했으면 스위치가 보이지 않는다.
      },
    );
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const set = useCallback(
    async (key: SettingKey, value: boolean): Promise<boolean> => {
      if (savingRef.current) {
        return false;
      }
      savingRef.current = true;
      setError(null);
      seq.current += 1;
      try {
        const updated = await updateSettings({ [key]: value });
        setValues(updated);
        announce(`${SETTING_LABELS[key]}: ${updated[key] === true ? '켜짐' : '꺼짐'}.`);
        return true;
      } catch (caught) {
        setError(toErrorMessage(caught));
        return false;
      } finally {
        savingRef.current = false;
      }
    },
    [announce],
  );

  return { values, error, set, refresh };
}
