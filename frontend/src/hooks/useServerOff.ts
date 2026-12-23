import { useState } from "react";

// 서버에서 꺼 둔 실험 기능인지. 날짜를 바꿔 다시 조회하는 동안에도 마지막 답을 기억해서, 꺼진 기능의 패널이 잠깐씩 보이지 않게 한다.
export function useServerOff(data: { enabled: boolean } | null): boolean {
  const [off, setOff] = useState(false);
  if (data && data.enabled === off) setOff(!data.enabled);
  return data ? !data.enabled : off;
}
