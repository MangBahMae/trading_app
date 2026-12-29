// 레이아웃 개편 컴포넌트(상단 바, 도구 막대, 그은 선 관리, 범례) 단위 테스트 - props만으로 렌더하므로 백엔드가 필요 없다.
import type { ComponentProps } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import AppTopBar, { AppNav } from "./AppTopBar";
import ChartLegend, { pickLegendIndex } from "./ChartLegend";
import IntervalSwitch from "./IntervalSwitch";
import LineManager from "./LineManager";
import IndicatorMenu from "./IndicatorMenu";
import ToolRail, { DRAW_TOOLS } from "./ToolRail";
import type { Candle, ManualLine } from "../types";

const candle = (date: string, open: number, close: number): Candle => ({
  date, open, high: Math.max(open, close) + 5, low: Math.min(open, close) - 5, close, volume: 1,
  ema9: null, ema20: null, ema50: null, ema200: null, rsi: null,
});
const candles = [candle("2026-03-08", 100, 110), candle("2026-03-09", 110, 100), candle("2026-03-10", 100, 120)];

describe("pickLegendIndex", () => {
  it("crosshair 캔들 > 선택 캔들 > 마지막 캔들 순서", () => {
    expect(candles[pickLegendIndex(candles, "2026-03-08", "2026-03-09")].date).toBe("2026-03-08");
    expect(candles[pickLegendIndex(candles, null, "2026-03-09")].date).toBe("2026-03-09");
    expect(candles[pickLegendIndex(candles, null, null)].date).toBe("2026-03-10");
  });
  it("찾을 수 없는 날짜(빈 공간 등)는 다음 후보로 넘어가고, 캔들이 없으면 -1", () => {
    expect(candles[pickLegendIndex(candles, "2099-01-01", "2026-03-09")].date).toBe("2026-03-09");
    expect(candles[pickLegendIndex(candles, "2099-01-01", "2098-01-01")].date).toBe("2026-03-10");
    expect(pickLegendIndex([], null, null)).toBe(-1);
  });
});

describe("ChartLegend", () => {
  const day = (date: string, open: number, close: number) => ({ ...candle(date, open, close), ema50: 55982.6, ema200: null, rsi: 45.26 });
  const days = [day("2026-03-09", 90, 100), day("2026-03-10", 100, 104.56), day("2026-03-11", 104, 99)];
  const legend = (props: Partial<ComponentProps<typeof ChartLegend>> = {}) =>
    <ChartLegend timeframe="1D" candles={days} selectedDate="2026-03-10" indicators={[]} {...props} />;

  it("1줄에 종목, 시/고/저/종(소수 두 자리), 앞 캔들 종가 대비 등락률", () => {
    const { rerender } = render(legend());
    const row = screen.getByTestId("chart-legend-ohlc");
    expect(row).toHaveTextContent("BTCUSDT · 1D시100.00고109.56저95.00종104.56+4.56%");
    expect(row).toHaveAttribute("data-date", "2026-03-10");
    const up = screen.getByText("+4.56%").className;
    rerender(legend({ hoverDate: "2026-03-11", timeframe: "1W" }));   // 십자선이 가리키는 날을 따라간다
    expect(row).toHaveTextContent("BTCUSDT · 1W시104.00");
    expect(screen.getByText("-5.32%").className).not.toBe(up);
    rerender(legend({ selectedDate: "2026-03-09" }));                 // 첫 캔들은 비교할 앞 캔들이 없다
    expect(row).toHaveTextContent(/종100\.00$/);
  });

  it("2줄은 켜 둔 지표만 그 선의 색으로 이름과 값. 버튼은 없다", () => {
    const { rerender } = render(legend({ indicators: [
      { key: "ema50", label: "EMA50", color: "#6a4fc4" }, { key: "ema200", label: "EMA200", color: "#1b1a17" }, { key: "rsi", label: "RSI", color: "#7a3fa8" },
    ] }));
    expect(screen.getByTestId("chart-legend-indicators")).toHaveTextContent("EMA50 55,983EMA200 -RSI 45.3");
    expect(screen.getByText("EMA50 55,983")).toHaveStyle({ color: "#6a4fc4" });
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    rerender(legend());
    expect(screen.queryByTestId("chart-legend-indicators")).toBeNull();
  });
});

describe("ToolRail", () => {
  it("4개 도구가 라디오 버튼으로 있고 현재 모드만 활성이다", () => {
    render(<ToolRail mode="zone" onChange={() => {}} />);
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    for (const tool of DRAW_TOOLS) {
      const radio = screen.getByRole("radio", { name: tool.label });
      if (tool.value === "zone") expect(radio).toBeChecked();
      else expect(radio).not.toBeChecked();
    }
  });

  it("캔들 선택 / 추세선, 수평선, 존 / 그은 선 관리 순서다", () => {
    render(<ToolRail mode="select" onChange={() => {}}><button type="button">그은 선 관리</button></ToolRail>);
    expect([...document.querySelectorAll("button")].map((el) => el.getAttribute("data-tip")?.split(" · ")[0] ?? el.textContent))
      .toEqual(["캔들 선택", "추세선", "수평선", "존", "그은 선 관리"]);
  });

  it("툴팁 문구에 이름과 클릭 횟수가 있다", () => {
    render(<ToolRail mode="select" onChange={() => {}} />);
    expect(screen.getByRole("radio", { name: /수평선/ })).toHaveAttribute("data-tip", "수평선 · 클릭 1번");
    expect(screen.getByRole("radio", { name: /추세선/ })).toHaveAttribute("data-tip", "추세선 · 클릭 2번");
    expect(screen.getByRole("radio", { name: /존/ })).toHaveAttribute("data-tip", "존 · 클릭 2번");
    expect(screen.getByRole("radio", { name: "캔들 선택" })).toHaveAttribute("data-tip", "캔들 선택");
  });

  it("누르면 해당 모드로 onChange", async () => {
    const onChange = vi.fn();
    render(<ToolRail mode="select" onChange={onChange} />);
    await userEvent.setup().click(screen.getByRole("radio", { name: /추세선/ }));
    expect(onChange).toHaveBeenCalledWith("trend");
  });
});

describe("IndicatorMenu", () => {
  const items = (onToggle = vi.fn()) => [[
    { key: "a", label: "EMA9", color: "#fff", active: true, onToggle },
    { key: "b", label: "RSI", color: "#f0f", active: false, onToggle: vi.fn() },
  ], []];
  const list = () => screen.queryByRole("group", { name: "인디케이터 목록" });

  it("누르면 열리고, 항목을 눌러도 열려 있으며, 항목은 role=checkbox + aria-checked다", async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();
    render(<IndicatorMenu groups={items(onToggle)}><span data-testid="extra">N K</span></IndicatorMenu>);
    const button = screen.getByRole("button", { name: "인디케이터" });
    expect(list()).toBeNull();
    expect(button).toHaveAttribute("aria-expanded", "false");
    await user.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("checkbox", { name: "EMA9" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "RSI" })).not.toBeChecked();
    expect(screen.getByTestId("extra")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "EMA9" }));
    expect(onToggle).toHaveBeenCalledTimes(1);
    expect(list()).toBeInTheDocument();
    await user.click(button);
    expect(list()).toBeNull();
  });

  it("바깥을 누르거나 Esc면 닫힌다. 열려 있을 때의 Esc는 차트까지 가지 않는다", async () => {
    const user = userEvent.setup();
    const chartKeyDown = vi.fn();
    window.addEventListener("keydown", chartKeyDown);
    render(<><IndicatorMenu groups={items()} /><p>차트</p></>);
    const button = screen.getByRole("button", { name: "인디케이터" });
    await user.click(button);
    await user.click(screen.getByText("차트"));
    expect(list()).toBeNull();
    await user.click(button);
    await user.keyboard("{Escape}");
    expect(list()).toBeNull();
    expect(chartKeyDown).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    expect(chartKeyDown).toHaveBeenCalledTimes(1);
    window.removeEventListener("keydown", chartKeyDown);
  });
});

describe("AppTopBar / AppNav", () => {
  it("왼쪽 정보, 메뉴 탭, 오른쪽 동작을 그리고 메뉴를 누르면 전환 콜백이 불린다", async () => {
    const onMenu = vi.fn();
    render(
      <AppTopBar
        left={<span>BTCUSDT · 1D</span>}
        nav={<AppNav menu="scanner" onMenu={onMenu} />}
        actions={<button type="button" aria-label="데이터 새로고침" />}
      />,
    );
    expect(screen.getByText("BTCUSDT · 1D")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "데이터 새로고침" })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "포지션 계산기" }));
    expect(onMenu).toHaveBeenCalledWith("position-sizing");
    await userEvent.setup().click(screen.getByRole("button", { name: "매매 기록" }));
    expect(onMenu).toHaveBeenCalledWith("trade-journal");
    expect(screen.queryByRole("button", { name: "신호 스캐너" })).not.toBeInTheDocument();
  });

  it("다른 화면에서는 메뉴에 신호 스캐너도 있고, 로고를 누르면 신호 스캐너로 간다", async () => {
    const onHome = vi.fn();
    const onMenu = vi.fn();
    render(<AppTopBar onHome={onHome} nav={<AppNav menu="trade-journal" onMenu={onMenu} />} />);
    expect(screen.getByRole("button", { name: "매매 기록" })).toHaveAttribute("aria-current", "page");
    await userEvent.setup().click(screen.getByRole("button", { name: "신호 스캐너" }));
    expect(onMenu).toHaveBeenCalledWith("scanner");
    await userEvent.setup().click(screen.getByRole("button", { name: "신호 스캐너로" }));
    expect(onHome).toHaveBeenCalledTimes(1);
  });
});

describe("IntervalSwitch (1D / 1W)", () => {
  it("1D/1W 라디오 버튼, 현재 값만 활성, 누르면 그 값으로 onChange", async () => {
    const onChange = vi.fn();
    render(<IntervalSwitch value="1D" onChange={onChange} />);
    expect(screen.getByRole("radio", { name: "1D" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "1W" })).not.toBeChecked();
    await userEvent.setup().click(screen.getByRole("radio", { name: "1W" }));
    expect(onChange).toHaveBeenCalledWith("1W");
  });
});

describe("ToolRail drawingEnabled=false (1W)", () => {
  it("선택 도구만 켜져 있고 그리기 도구는 비활성이며 툴팁에 이유가 있다", async () => {
    const onChange = vi.fn();
    render(<ToolRail mode="select" onChange={onChange} drawingEnabled={false} />);
    expect(screen.getByRole("radio", { name: "캔들 선택" })).toBeEnabled();
    for (const name of [/수평선 그리기/, /추세선 그리기/, /존 그리기/]) {
      const radio = screen.getByRole("radio", { name });
      expect(radio).toBeDisabled();
      expect(radio.getAttribute("data-tip")).toContain("1D에서만 그릴 수 있음");
    }
    await userEvent.setup().click(screen.getByRole("radio", { name: /추세선 그리기/ }));
    expect(onChange).not.toHaveBeenCalled();
  });
  it("기본(1D)은 전부 활성", () => {
    render(<ToolRail mode="select" onChange={() => {}} />);
    for (const r of screen.getAllByRole("radio")) expect(r).toBeEnabled();
  });
});

describe("LineManager (그은 선 관리)", () => {
  const lines: ManualLine[] = [
    { id: 1, symbol: "BTCUSDT", interval: "1d", line_type: "horizontal", time1: null, price1: 60000, time2: null, price2: null, created_at: "x", label: "수평선 60,000" },
  ];
  const list = () => screen.queryByRole("group", { name: "그은 선 목록" });

  it("누르면 옆에 목록이 열리고, 삭제할 수 있고, 바깥을 누르거나 Esc면 닫힌다", async () => {
    const user = userEvent.setup();
    const onDelete = vi.fn();
    render(<><LineManager lines={lines} onDelete={onDelete} /><p>차트</p></>);
    const button = screen.getByRole("button", { name: "그은 선 관리" });
    expect(list()).toBeNull();
    await user.click(button);
    expect(list()).toHaveTextContent("그은 선 관리 (1개)");
    await user.click(screen.getByRole("button", { name: "삭제" }));
    expect(onDelete).toHaveBeenCalledWith(1);
    expect(list()).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(list()).toBeNull();
    await user.click(button);
    await user.click(screen.getByText("차트"));
    expect(list()).toBeNull();
  });

  it("읽기 전용(1W)이면 목록만 보이고 삭제 버튼이 없다. 하나도 없으면 없다고 쓴다", async () => {
    const { rerender } = render(<LineManager lines={lines} onDelete={vi.fn()} readOnly />);
    await userEvent.setup().click(screen.getByRole("button", { name: "그은 선 관리" }));
    expect(screen.getByText(/편집은 1D에서/)).toBeInTheDocument();
    expect(screen.getByText("수평선 60,000")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "삭제" })).not.toBeInTheDocument();
    rerender(<LineManager lines={[]} onDelete={vi.fn()} />);
    expect(screen.getByText("아직 그은 선이 없습니다.")).toBeInTheDocument();
  });
});
