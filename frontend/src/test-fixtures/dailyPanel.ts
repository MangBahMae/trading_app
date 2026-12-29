import { screen, within } from "@testing-library/react";

// 일봉 신호 패널의 롱/숏 카드 이름: ["롱 신호 1개", "숏 신호 0개"]
export const sideCounts = () => screen.getAllByRole("group", { name: /^(롱|숏) 신호 \d+개$/ }).map((card) => card.getAttribute("aria-label"));

const rows = (name: string) => {
  const list = screen.queryByRole("list", { name });
  return list ? within(list).getAllByRole("listitem") : [];
};

// 센 신호 한 줄씩: "롱 EMA50 지지"
export const countedRows = () => rows("센 신호").map((li) => `${within(li).getByRole("img").getAttribute("aria-label")} ${li.textContent}`);
export const excludedRows = () => rows("개수에서 뺀 신호").map((li) => li.textContent);

// 선 아래 회색 글씨 한 줄씩(줄바꿈은 " / "). 없으면 빈 배열
export const noteRows = () => [...(screen.queryByRole("group", { name: "참고" })?.children ?? [])]
  .filter((el) => el.getAttribute("data-kind") !== "excluded")
  .map((el) => [...el.childNodes].map((node) => (node.nodeName === "BR" ? " / " : node.textContent)).join(""));
