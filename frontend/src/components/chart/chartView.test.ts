import { describe, expect, it } from "vitest";
import { formatPrice, minBarSpacing, paneLayout, periodRange, rightOffsetBars, RSI_MARGINS, showsWholePeriod } from "./chartView";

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

describe("표시 기간 맞추기", () => {
  it("오른쪽 빈 공간은 25봉이고 봉이 적으면 줄인다", () => {
    expect(rightOffsetBars(1762)).toBe(25);
    expect(rightOffsetBars(181)).toBe(25);
    expect(rightOffsetBars(26)).toBe(7);
  });

  it("폰 너비에서도 전체 기간이 들어갈 만큼 봉 간격 하한을 낮춘다", () => {
    const bars = 1762;
    const width = 340;
    expect(minBarSpacing(width, bars) * (bars + rightOffsetBars(bars))).toBeLessThan(width);
    expect(minBarSpacing(1000, 181)).toBe(0.5);
    expect(minBarSpacing(0, bars)).toBe(0.5);
  });

  it("첫 봉이 왼쪽 끝에서 잘리지 않게 반 칸 앞에서 시작한다", () => {
    expect(periodRange(26)).toEqual({ from: -0.5, to: 32 });
  });

  it("기간 전체를 보고 있을 때만 맞춘 상태로 본다", () => {
    expect(showsWholePeriod({ from: 0, to: 180 + 25 }, 181)).toBe(true);
    expect(showsWholePeriod({ from: 60, to: 180 + 25 }, 181)).toBe(false);
    expect(showsWholePeriod({ from: 0, to: 120 }, 181)).toBe(false);
    expect(showsWholePeriod(null, 181)).toBe(false);
  });
});
