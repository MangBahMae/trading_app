import { useCallback, useState } from "react";

// 켜짐/꺼짐을 브라우저에 저장해서 새로고침해도 유지한다. 저장소를 못 쓰는 환경에서는 그 화면에서만 유지된다.
export function useStoredSwitch(key: string, initial: boolean): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => {
    try {
      const saved = localStorage.getItem(key);
      return saved === null ? initial : saved === "on";
    } catch {
      return initial;
    }
  });
  const change = useCallback((next: boolean) => {
    setOn(next);
    try {
      localStorage.setItem(key, next ? "on" : "off");
    } catch {
      // 저장하지 못해도 화면은 바뀐다
    }
  }, [key]);
  return [on, change];
}
