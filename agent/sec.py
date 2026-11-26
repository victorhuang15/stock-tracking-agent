"""SEC EDGAR filings (free, official). Docs: https://www.sec.gov/search-filings/edgar-application-programming-interfaces"""
from __future__ import annotations

import datetime as dt
import functools
import re
import time

import requests

ITEM_8K = {
    "1.01": "Material agreement", "1.02": "Agreement terminated", "2.01": "Acquisition/disposition",
    "2.02": "Earnings results", "2.03": "New debt obligation", "2.05": "Restructuring costs",
    "2.06": "Impairment", "3.02": "Unregistered equity sale", "5.02": "Exec/director change",
    "5.07": "Shareholder vote", "7.01": "Reg FD disclosure", "8.01": "Other events", "9.01": "Exhibits",
}


class SEC:
    def __init__(self, user_agent: str):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})

    def _get(self, url: str):
        time.sleep(0.15)  # SEC fair-access: <=10 req/s
        r = self.s.get(url, timeout=30)
        r.raise_for_status()
        return r

    @functools.cached_property
    def ticker_map(self) -> dict[str, str]:
        data = self._get("https://www.sec.gov/files/company_tickers.json").json()
        return {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in data.values()}

    def recent_filings(self, ticker: str, forms: list[str], lookback_days: int = 30) -> list[dict]:
        cik = self.ticker_map.get(ticker.upper())
        if not cik:
            return []
        sub = self._get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()
        rec = sub["filings"]["recent"]
        cutoff = (dt.date.today() - dt.timedelta(days=lookback_days)).isoformat()
        out = []
        for i, form in enumerate(rec["form"]):
            date = rec["filingDate"][i]
            if date < cutoff:
                break
            if form not in forms:
                continue
            acc = rec["accessionNumber"][i].replace("-", "")
            items = rec.get("items", [""] * len(rec["form"]))[i]
            desc = rec.get("primaryDocDescription", [""] * len(rec["form"]))[i]
            labels = [ITEM_8K.get(x.strip(), x.strip()) for x in items.split(",") if x.strip() and x.strip() != "9.01"]
            out.append({
                "form": form, "date": date,
                "what": ", ".join(labels) if labels else (desc or form),
                "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{rec['primaryDocument'][i]}",
            })
        return out

    def insider_summary(self, filings: list[dict]) -> dict:
        f4 = [f for f in filings if f["form"] == "4"]
        f144 = [f for f in filings if f["form"] == "144"]
        return {"form4_count": len(f4), "form144_count": len(f144)}

    def latest_earnings_release(self, ticker: str, lookback_days: int = 120) -> dict | None:
        """Find the most recent 8-K Item 2.02 and pull the Ex-99.1 press release text (first ~6k chars)."""
        for f in self.recent_filings(ticker, ["8-K"], lookback_days):
            if "Earnings" not in f["what"]:
                continue
            folder = f["url"].rsplit("/", 1)[0]
            try:
                idx = self._get(folder + "/index.json").json()
                primary = f["url"].rsplit("/", 1)[1]
                htms = [it["name"] for it in idx["directory"]["item"]
                        if it["name"].lower().endswith((".htm", ".html")) and it["name"] != primary
                        and not re.match(r"(R\d+\.htm|.*-index(-headers)?\.html)$", it["name"])]
                ex = next((n for n in htms if re.search(r"(ex|exhibit)[-_]?99|99[-_.]?1|991", n, re.I)
                           and "slide" not in n.lower()), None)
                # Some issuers name it after the release itself, e.g. Nvidia's "q3fy27pr.htm"
                ex = ex or next((n for n in htms if re.search(r"press|release|pr\d*\.html?$|earn", n, re.I)
                                 and not re.search(r"slide|cfo|supplement|commentary", n, re.I)), None)
                if not ex:
                    return {**f, "text": ""}
                html = self._get(f"{folder}/{ex}").text
                text = re.sub(r"<[^>]+>", " ", html)
                text = re.sub(r"&#\d+;|&nbsp;|&amp;", " ", text)
                text = re.sub(r"\s+", " ", text).strip()
                return {**f, "exhibit_url": f"{folder}/{ex}", "text": text[:6000]}
            except Exception:
                return {**f, "text": ""}
        return None
