import os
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


def calc_f_score(ticker):
    stock = yf.Ticker(ticker)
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


def send_telegram_msg(token, chat_id, message):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message}
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise ValueError("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing")

    lines = ["📊 5대 섹터 주가 & F-Score 알림", ""]

    for sector, tickers in SECTORS.items():
        lines.append(f"[{sector}]")
        for ticker in tickers:
            stock = yf.Ticker(ticker)
            hist = stock.history(period="5d")
            if hist is None or hist.empty:
                lines.append(f"- {ticker}: 데이터 없음")
                continue
            price = float(hist["Close"].iloc[-1])
            score, checks = calc_f_score(ticker)
            tag = "PASS" if checks > 0 and score >= max(4, (checks + 1) // 2) else "WATCH"
            lines.append(f"- {ticker}: ${price:,.2f} | F-Score {score}/{checks} ({tag})")
        lines.append("")

    message = "\n".join(lines).strip()
    send_telegram_msg(token, chat_id, message)


if __name__ == "__main__":
    main()
