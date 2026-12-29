// 제안 존: 켜기/끄기, 1W, 서버에서 끈 경우, 저장/지우기 요청. 요청은 가짜라 실제 도형 DB에 저장되지 않는다.
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import SignalScanner from "./SignalScanner";
import type { ChartSuggestion } from "../components/chart/TvChart";
import type { ZoneSuggestion } from "../types";

const first: ZoneSuggestion = { time1: "2026-09-09", price1: 87973.89, time2: "2026-11-17", price2: 86466.11 };
const second: ZoneSuggestion = { time1: "2026-01-26", price1: 63524.03, time2: "2026-11-17", price2: 62016.25 };

interface ChartProps {
  zoneSuggestions: ChartSuggestion[];
  lines: unknown[];
  onSaveSuggestion: (zone: ZoneSuggestion) => Promise<number>;
  onDismissSuggestion: (zone: ZoneSuggestion) => Promise<void>;
}
let chart: ChartProps;
vi.mock("../components/chart/TvChart", () => ({ default: (props: ChartProps) => { chart = props; return <div />; } }));

let served: ZoneSuggestion[] | null;
let posts: { url: string; body: unknown }[];
let answer: () => Promise<Response>;
let dashboard: () => Promise<Response>;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const response = (weekly: boolean) => json({
  candles: [{ date: "2026-10-28", open: 97, high: 99, low: 94, close: 97, volume: 300, ema9: null, ema20: null, ema50: null, ema200: null, rsi: null }],
  date_range: { min: "2026-10-28", max: "2026-10-28" }, signals: {}, manual_lines: [], divergence_markers: [],
  ...(!weekly && { zone_suggestions: served }),
});

beforeEach(() => {
  localStorage.clear();
  served = [first, second];
  posts = [];
  answer = async () => json({ id: 9 });
  dashboard = async () => response(false);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      posts.push({ url: url.replace(/^.*(?=\/api\/)/, ""), body: JSON.parse(String(init.body)) });
      return answer();
    }
    return url.includes("weekly") ? response(true) : dashboard();
  }));
});
afterEach(() => { vi.unstubAllGlobals(); });

async function open() {
  const view = render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByTitle(/데이터 범위:/);
  return view;
}
const shown = () => chart.zoneSuggestions.map(({ saving, ...zone }) => (saving ? { ...zone, saving } : zone));
const toggle = (name: string) => screen.queryByRole("switch", { name });

it("처음에는 켜져 있고, 끈 것은 새로고침해도 유지된다", async () => {
  const user = userEvent.setup();
  const { unmount } = await open();
  expect(shown()).toEqual([first, second]);
  await user.click(toggle("제안 존 켜짐")!);
  expect(shown()).toEqual([]);
  expect(toggle("패턴 켜짐")).toBeChecked();   // 서로 따로 켜고 끈다
  unmount();
  await open();
  expect(toggle("제안 존 꺼짐")).not.toBeChecked();
  expect(shown()).toEqual([]);
  await user.click(toggle("제안 존 꺼짐")!);
  expect(shown()).toEqual([first, second]);
});

it("1W에는 제안도 버튼도 없다", async () => {
  const user = userEvent.setup();
  await open();
  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect(shown()).toEqual([]);
  expect(screen.queryByRole("switch")).toBeNull();
});

it("서버에서 끄면(null) 제안도 버튼도 없다", async () => {
  served = null;
  await open();
  expect(shown()).toEqual([]);
  expect(toggle("패턴 켜짐")).toBeInTheDocument();
  expect(screen.queryByRole("switch", { name: /제안 존/ })).toBeNull();
});

it("제안은 롱/숏 개수와 그은 선 관리에 들어가지 않는다", async () => {
  await open();
  expect(screen.getAllByRole("button", { name: /^(롱|숏)/ }).map((b) => b.textContent)).toEqual(["롱 0", "숏 0"]);
  expect(chart.lines).toEqual([]);
});

it("저장: 제안 그대로 보내고 새 존의 id를 돌려준다. 새 데이터가 올 때까지는 다시 못 누르게 그려 둔다", async () => {
  await open();
  let deliver = () => {};
  dashboard = () => new Promise((resolve) => { deliver = () => resolve(response(false)); });
  let id = 0;
  await act(async () => { id = await chart.onSaveSuggestion({ ...first, saving: false } as ZoneSuggestion); });
  expect(id).toBe(9);
  expect(posts).toEqual([{ url: "/api/zone-suggestions/save", body: first }]);
  expect(shown()).toEqual([{ ...first, saving: true }, second]);
  served = [second];
  await act(async () => { deliver(); });
  expect(shown()).toEqual([second]);
});

it("지우기: 누르자마자 사라지고 다시 불러온다", async () => {
  await open();
  let reply = () => {};
  answer = () => new Promise((resolve) => { reply = () => resolve(json({ ok: true })); });
  let done: Promise<void>;
  act(() => { done = chart.onDismissSuggestion(first); });
  expect(shown()).toEqual([second]);
  served = [second];
  await act(async () => { reply(); await done; });
  expect(posts).toEqual([{ url: "/api/zone-suggestions/dismiss", body: first }]);
  expect(shown()).toEqual([second]);
});

it.each([["onSaveSuggestion", "제안 존 저장 실패: 500"], ["onDismissSuggestion", "제안 존 지우기 실패: 500"]] as const)(
  "%s 실패: 제안을 그대로 두고 문구를 넘긴다", async (action, message) => {
    await open();
    answer = async () => json({}, 500);
    await act(async () => { await expect(chart[action](first)).rejects.toThrow(message); });
    expect(shown()).toEqual([first, second]);
  });
