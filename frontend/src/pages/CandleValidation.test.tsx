import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api/candleValidation";
import CandleValidation from "./CandleValidation";

afterEach(() => vi.restoreAllMocks());

describe("고정 BTC 캔들 검증 화면", () => {
  it("실제 집계에서 방향·기간·발행일을 바꾸고 별도 비용 후 표본을 조회한다", async () => {
    const user = userEvent.setup();
    render(<CandleValidation />);
    await screen.findByRole("button", { name: /롱 신호/ }, { timeout: 10000 });
    await user.click(screen.getByRole("button", { name: /숏 신호/ }));
    await user.click(screen.getByRole("button", { name: "10봉" }));
    expect(screen.getByRole("heading", { name: "숏 신호 · 10봉 관찰" })).toBeInTheDocument();
    expect(screen.getByText("조건을 맞춘 무신호일")).toBeInTheDocument();
    expect(screen.getByText(/직전 상승 중 숏 .*하락 마감/)).toBeInTheDocument();
    const picker = screen.getByRole("combobox", { name: "신호 발행일" });
    const dates = within(picker).getAllByRole("option") as HTMLOptionElement[];
    expect(dates.length).toBeGreaterThan(1);
    await user.selectOptions(picker, dates[1].value);
    expect(screen.getByRole("img", { name: new RegExp(dates[1].value) })).toBeInTheDocument();
    await user.click(screen.getByText("일자별 시가·고가·저가·종가 보기"));
    const evidence = screen.getByRole("region", { name: "개별 신호 근거" });
    expect(within(evidence).getByRole("rowheader", { name: dates[1].value })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "비용 후 모의매매" }));
    await user.click(screen.getByRole("button", { name: "시간순 뒤 30%" }));
    expect(screen.getByRole("heading", { name: /시간순 뒤 30% · 청산/ })).toBeVisible();
    expect(screen.getByText("평균 순수익률")).toBeVisible();
    expect(screen.queryByText("방향 적중률 비교")).not.toBeInTheDocument();
  });

  it("요청 오류에서 다시 시도하고 빈 집계에는 임의 수치를 표시하지 않는다", async () => {
    const user = userEvent.setup();
    const request = vi.spyOn(api, "getCandleValidation")
      .mockRejectedValueOnce(new Error("집계 요청 실패"))
      .mockResolvedValueOnce({
        observations: {
          dataset: { symbol: "BTCUSDT", first_day: "2022-01-01", last_day: "2022-01-01", bars: 1, source: "테스트" },
          policy: { neutral_band_pct: 1, context_bars: 10, volatility_cut_pct: 3, block_days: 30, horizons: [1, 3, 5, 10] },
          counts: { long: 0, short: 0, simultaneous_days: 0, invalidated: 0, reference: 0, no_signal_days: 1 },
          cases: [], rows: [],
        },
        trades: {
          split_day: "2022-01-01", segments: [],
          policy: { stop_pct: 2, target_pct: 4, max_bars: 10, fee_pct_per_side: 0.05, slippage_pct_per_side: 0.05, early_sample_pct: 70 },
        },
      });
    render(<CandleValidation />);
    expect(screen.getByRole("status")).toHaveTextContent("불러오는 중");
    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByText("선택한 방향과 기간의 관찰 결과가 없습니다.")).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(2);
  });
});
