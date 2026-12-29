import { useEffect, useRef, type RefObject } from "react";

// 열려 있는 동안 바깥을 누르거나 Esc를 누르면 닫는다. 돌려주는 ref를 여는 버튼과 내용을 함께 감싼 요소에 단다.
// Esc는 여기서 멈춘다 - 차트의 Esc(그리기 취소, 잰 것 지우기)까지 한꺼번에 되지 않게.
export function useDismiss<T extends HTMLElement>(open: boolean, close: () => void): RefObject<T | null> {
  const ref = useRef<T>(null);
  const closeRef = useRef(close);
  useEffect(() => { closeRef.current = close; });
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) closeRef.current();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      closeRef.current();
    };
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [open]);
  return ref;
}
