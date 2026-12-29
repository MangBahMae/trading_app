// 테스트용: 상단 바의 인디케이터 메뉴를 (닫혀 있으면) 열고 항목을 찾는다. 다른 곳을 누르면 메뉴가 닫히므로 쓸 때마다 다시 찾는다.
import { fireEvent, screen } from "@testing-library/react";

export function openIndicators(): void {
  if (screen.queryByRole("group", { name: "인디케이터 목록" })) return;
  fireEvent.click(screen.getByRole("button", { name: "인디케이터" }));
}

export function indicator(name: string): HTMLElement {
  openIndicators();
  return screen.getByRole("checkbox", { name });
}

export function queryIndicator(name: string): HTMLElement | null {
  openIndicators();
  return screen.queryByRole("checkbox", { name });
}
