import { describe, expect, it } from "vitest";
import { formatPrice, initialRange, INITIAL_VISIBLE_BARS, minBarSpacing, paneLayout, rightOffsetBars, RSI_MARGINS, showsInitialRange } from "./chartView";

describe("차트 세로 배치", () => {
  it("RSI가 꺼져 있으면 거래량이 맨 아래 20%를 쓰고 캔들과 겹치지 않는다", () => {
    const { price, volume } = paneLayout(false);
    expect(volume).toEqual({ top: 0.8, bottom: 0 });
    expect(1 - price.bottom).toBeLessThan(volume.top);
    expect(1 - price.bottom).toBeGreaterThan(0.75);
  });

  it("RSI를 켜면 예전 배치 그대로 아래에 RSI 자리가 생긴다", () => {
    const { price, volume } = paneLayout(true);
    expect(price).toEqual({ top: 0.05, bottom: 0.45 });
    expect(volume).toEqual({ top: 0.55, bottom: 0.25 });
    expect(1 - volume.bottom).toBeLessThan(RSI_MARGINS.top);
    expect(paneLayout(true, true).volume).toEqual({ top: 0.58, bottom: 0.25 });
  });
});

describe("가격 눈금", () => {
  it("0보다 작은 값은 비우고 나머지는 소수 둘째 자리까지 보인다", () => {
    expect(formatPrice(-10000)).toBe("");
    expect(formatPrice(-0.01)).toBe("");
    expect(formatPrice(-1e-9)).toBe("0.00");
    expect(formatPrice(0)).toBe("0.00");
    expect(formatPrice(81343.5)).toBe("81343.50");
  });
});

describe("처음 보이는 범위", () => {
  it("오른쪽 빈 공간은 45봉이고 봉이 적으면 줄인다", () => {
    expect(rightOffsetBars(1762)).toBe(45);
    expect(rightOffsetBars(181)).toBe(45);
    expect(rightOffsetBars(26)).toBe(7);
  });

  it("폰 너비에서도 전체가 들어갈 만큼 봉 간격 하한을 낮춘다", () => {
    const bars = 1762;
    const width = 340;
    expect(minBarSpacing(width, bars) * (bars + rightOffsetBars(bars))).toBeLessThan(width);
    expect(minBarSpacing(1000, 181)).toBe(0.5);
    expect(minBarSpacing(0, bars)).toBe(0.5);
  });

  it("마지막 260개만 보이고, 첫 봉이 왼쪽 끝에서 잘리지 않게 반 칸 앞에서 시작한다", () => {
    expect(INITIAL_VISIBLE_BARS).toBe(260);
    expect(initialRange(1819)).toEqual({ from: 1558.5, to: 1863 });
    expect(initialRange(260)).toEqual({ from: -0.5, to: 304 });
    expect(initialRange(26)).toEqual({ from: -0.5, to: 32 });   // 260개가 안 되면 전부
  });

  it("확대하거나 옮기지 않았을 때만 처음 화면으로 본다", () => {
    const { from, to } = initialRange(1819);
    expect(showsInitialRange({ from: from + 3, to }, 1819)).toBe(true);
    expect(showsInitialRange({ from: from + 60, to }, 1819)).toBe(false);
    expect(showsInitialRange({ from: from - 60, to: to - 60 }, 1819)).toBe(false);
    expect(showsInitialRange(null, 1819)).toBe(false);
    expect(showsInitialRange({ from, to }, 0)).toBe(false);
  });
});
