import os
import time
import requests
import yfinance as yf

SECTORS = {
    "AI": ["MSFT", "GOOGL", "AMZN", "PLTR", "META", "SNOW"],
    "반도체": ["NVDA", "AVGO", "TSM", "AMD", "ASML", "MU"],
    "전력": ["VRT", "CEG", "VST", "CCJ", "GEV", "OKLO"],
    "생명공학": ["LLY", "NVO", "VRTX", "REGN", "ISRG", "RXRX", "TEM"],
    "우주": ["RKLB", "ASTS", "LMT", "RTX", "NOC", "KTOS"],
}


def _safe_series(df, candidates):
    if df is None or df.empty:
        return None
    for name in candidates:
        if name in df.index:
            s = df.loc[name].dropna()
            if len(s) >= 1:
                return s
    return None


def _to_float(val):
    if val is None:
        return None
    try:
        f = float(val)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _fmt_pct(val, signed=True):
    if val is None:
        return "N/A"
    return f"{val:+.1f}%" if signed else f"{val:.1f}%"


def _fmt_num(val, suffix="", decimals=1):
    if val is None:
        return "N/A"
    return f"{val:.{decimals}f}{suffix}"


def _fmt_money_compact(val):
    if val is None:
        return "N/A"
    sign = "-" if val < 0 else ""
    v = abs(val)
    if v >= 1e12:
        return f"{sign}${v/1e12:.2f}T"
    if v >= 1e9:
        return f"{sign}${v/1e9:.1f}B"
    if v >= 1e6:
        return f"{sign}${v/1e6:.1f}M"
    return f"{sign}${v:,.0f}"


def calc_f_score(stock):
    try:
        inc = stock.quarterly_income_stmt
        if inc is None or inc.empty:
            inc = stock.financials
        bs = stock.quarterly_balance_sheet
        if bs is None or bs.empty:
            bs = stock.balance_sheet
        cf = stock.quarterly_cashflow
        if cf is None or cf.empty:
            cf = stock.cashflow

        score = 0
        max_checks = 0

        net_inc = _safe_series(inc, ["Net Income", "Net Income Common Stockholders"])
        if net_inc is not None:
            max_checks += 1
            if float(net_inc.iloc[0]) > 0:
                score += 1

        ocf = _safe_series(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
        if ocf is not None:
            max_checks += 1
            if float(ocf.iloc[0]) > 0:
                score += 1

        assets = _safe_series(bs, ["Total Assets"])
        if net_inc is not None and assets is not None and len(assets) >= 2:
            roa_curr = float(net_inc.iloc[0]) / float(assets.iloc[0]) if float(assets.iloc[0]) else 0
            roa_prev = float(net_inc.iloc[1]) / float(assets.iloc[1]) if float(assets.iloc[1]) else 0
            max_checks += 1
            if roa_curr > roa_prev:
                score += 1

        if ocf is not None and net_inc is not None:
            max_checks += 1
            if float(ocf.iloc[0]) > float(net_inc.iloc[0]):
                score += 1

        ltd = _safe_series(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
        if ltd is not None and len(ltd) >= 2:
            max_checks += 1
            if float(ltd.iloc[0]) <= float(ltd.iloc[1]):
                score += 1

        curr_ratio_ca = _safe_series(bs, ["Current Assets"])
        curr_ratio_cl = _safe_series(bs, ["Current Liabilities"])
        if curr_ratio_ca is not None and curr_ratio_cl is not None and len(curr_ratio_ca) >= 2 and len(curr_ratio_cl) >= 2:
            cr_curr = float(curr_ratio_ca.iloc[0]) / float(curr_ratio_cl.iloc[0]) if float(curr_ratio_cl.iloc[0]) else 0
            cr_prev = float(curr_ratio_ca.iloc[1]) / float(curr_ratio_cl.iloc[1]) if float(curr_ratio_cl.iloc[1]) else 0
            max_checks += 1
            if cr_curr > cr_prev:
                score += 1

        shares = _safe_series(bs, ["Share Issued", "Ordinary Shares Number"])
        if shares is not None and len(shares) >= 2:
            max_checks += 1
            if float(shares.iloc[0]) <= float(shares.iloc[1]):
                score += 1

        rev = _safe_series(inc, ["Total Revenue"])
        gp = _safe_series(inc, ["Gross Profit"])
        if rev is not None and gp is not None and len(rev) >= 2 and len(gp) >= 2:
            gm_curr = float(gp.iloc[0]) / float(rev.iloc[0]) if float(rev.iloc[0]) else 0
            gm_prev = float(gp.iloc[1]) / float(rev.iloc[1]) if float(rev.iloc[1]) else 0
            max_checks += 1
            if gm_curr > gm_prev:
                score += 1

        if rev is not None and assets is not None and len(rev) >= 2 and len(assets) >= 2:
            at_curr = float(rev.iloc[0]) / float(assets.iloc[0]) if float(assets.iloc[0]) else 0
            at_prev = float(rev.iloc[1]) / float(assets.iloc[1]) if float(assets.iloc[1]) else 0
            max_checks += 1
            if at_curr > at_prev:
                score += 1

        return score, max_checks
    except Exception:
        return 0, 0


def calc_quarterly_metrics(stock, info):
    rev_qoq = None
    rev_yoy = None
    try:
        q_inc = stock.quarterly_income_stmt
        rev_s = _safe_series(q_inc, ["Total Revenue"])
        if rev_s is not None and len(rev_s) >= 2:
            r0, r1 = _to_float(rev_s.iloc[0]), _to_float(rev_s.iloc[1])
            if r0 is not None and r1 and r1 != 0:
                rev_qoq = ((r0 - r1) / abs(r1)) * 100
        if rev_s is not None and len(rev_s) >= 5:
            r0, r4 = _to_float(rev_s.iloc[0]), _to_float(rev_s.iloc[4])
            if r0 is not None and r4 and r4 != 0:
                rev_yoy = ((r0 - r4) / abs(r4)) * 100
    except Exception:
        pass

    if rev_yoy is None:
        info_rev_growth = _to_float(info.get("revenueGrowth"))
        if info_rev_growth is not None:
            rev_yoy = info_rev_growth * 100

    eps_surprise_label = "N/A"
    try:
        eh = stock.earnings_history
        if eh is not None and not eh.empty:
            row = eh.iloc[-1]
            est = _to_float(row.get("epsEstimate"))
            act = _to_float(row.get("epsActual"))
            sur = _to_float(row.get("epsDifference"))
            if act is not None and est is not None and est != 0:
                pct = ((act - est) / abs(est)) * 100
                verdict = "Beat" if pct > 0.5 else ("Miss" if pct < -0.5 else "Inline")
                eps_surprise_label = f"{verdict} {pct:+.1f}%"
            elif sur is not None:
                verdict = "Beat" if sur > 0 else ("Miss" if sur < 0 else "Inline")
                eps_surprise_label = f"{verdict} ({sur:+.2f})"
    except Exception:
        pass

    next_earnings = "N/A"
    try:
        cal = stock.calendar
        if isinstance(cal, dict):
            ed = cal.get("Earnings Date")
            if isinstance(ed, list) and ed:
                next_earnings = str(ed[0])[:10]
        elif cal is not None and not cal.empty and "Earnings Date" in cal.index:
            val = cal.loc["Earnings Date"].iloc[0]
            next_earnings = str(val)[:10]
    except Exception:
        pass

    return rev_qoq, rev_yoy, eps_surprise_label, next_earnings


def format_ticker_block(ticker, price, day_chg_pct, score, checks, tag, stock):
    info = {}
    try:
        info = stock.info or {}
    except Exception:
        info = {}

    if day_chg_pct is None:
        prev_close = _to_float(info.get("previousClose"))
        if prev_close and prev_close > 0:
            day_chg_pct = ((price - prev_close) / prev_close) * 100

    fwd_pe = _to_float(info.get("forwardPE"))
    pbr = _to_float(info.get("priceToBook"))
    peg = _to_float(info.get("pegRatio"))

    eps_ttm = _to_float(info.get("trailingEps"))
    eps_fwd = _to_float(info.get("forwardEps"))
    roe = _to_float(info.get("returnOnEquity"))
    roe_pct = roe * 100 if roe is not None else None
    op_margin = _to_float(info.get("operatingMargins"))
    op_margin_pct = op_margin * 100 if op_margin is not None else None

    fcf = _to_float(info.get("freeCashflow"))
    div_yield = _to_float(info.get("dividendYield"))
    div_pct = div_yield * 100 if div_yield is not None else None
    dte = _to_float(info.get("debtToEquity"))

    high_52w = _to_float(info.get("fiftyTwoWeekHigh"))
    dd_52w = ((price - high_52w) / high_52w * 100) if (high_52w and high_52w > 0) else None

    low_52w = _to_float(info.get("fiftyTwoWeekLow"))
    up_52w_low = ((price - low_52w) / low_52w * 100) if (low_52w and low_52w > 0) else None
    low_52w_str = f"${low_52w:,.2f}" if low_52w is not None else "N/A"

    target_mean = _to_float(info.get("targetMeanPrice"))
    upside = ((target_mean - price) / price * 100) if (target_mean and price > 0) else None

    rev_qoq, rev_yoy, eps_surprise_label, next_earnings = calc_quarterly_metrics(stock, info)

    eps_str = f"{_fmt_num(eps_ttm, '', 2)}→{_fmt_num(eps_fwd, '', 2)}"
    return "\n".join([
        f"🔹 {ticker} ${price:,.2f} ({_fmt_pct(day_chg_pct)}) | F-Score {score}/{checks} ({tag})",
        f"├ 가치: FwdPE {_fmt_num(fwd_pe)} | PBR {_fmt_num(pbr)} | PEG {_fmt_num(peg, '', 2)}",
        f"├ 수익: EPS {eps_str} | ROE {_fmt_pct(roe_pct, False)} | 영업률 {_fmt_pct(op_margin_pct, False)}",
        f"├ 현금: FCF {_fmt_money_compact(fcf)} | 배당 {_fmt_pct(div_pct, False)} | D/E {_fmt_num(dte)}",
        f"├ 실적: {eps_surprise_label} | QoQ {_fmt_pct(rev_qoq)} | YoY {_fmt_pct(rev_yoy)} | 다음 {next_earnings}",
        f"└ 위치: 고점대비 {_fmt_pct(dd_52w)} | 52주저점 {low_52w_str} ({_fmt_pct(up_52w_low)}) | 목표가괴리 {_fmt_pct(upside)}",
    ])


def send_telegram_msg(token, chat_id, message):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message}
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise ValueError("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing")

    sectors = list(SECTORS.items())
    total_sectors = len(sectors)

    for idx, (sector, tickers) in enumerate(sectors, start=1):
        lines = [f"📊 [{sector}] 주가·F-Score·실적 리포트", ""]
        for ticker in tickers:
            stock = yf.Ticker(ticker)
            hist = stock.history(period="5d")
            if hist is None or hist.empty:
                lines.append(f"- {ticker}: 데이터 없음")
                continue
            closes = hist["Close"].dropna()
            if closes.empty:
                lines.append(f"- {ticker}: 가격 파싱 실패")
                continue
            price = _to_float(closes.iloc[-1])
            if price is None:
                lines.append(f"- {ticker}: 가격 파싱 실패")
                continue
            day_chg_pct = None
            if len(closes) >= 2:
                prev_price = _to_float(closes.iloc[-2])
                if prev_price and prev_price > 0:
                    day_chg_pct = ((price - prev_price) / prev_price) * 100

            score, checks = calc_f_score(stock)
            tag = "PASS" if checks > 0 and score >= max(4, (checks + 1) // 2) else "WATCH"
            lines.append(format_ticker_block(ticker, price, day_chg_pct, score, checks, tag, stock))
            lines.append("")

        if idx == total_sectors:
            lines.append("※ 본 메시지는 공시·재무 데이터 기반 참고 정보이며 투자 권유가 아닙니다.")

        message = "\n".join(lines).strip()
        send_telegram_msg(token, chat_id, message)
        if idx < total_sectors:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
