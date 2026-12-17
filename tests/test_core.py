import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest
import requests
from bs4 import BeautifulSoup

import config
import http_utils
import news_client
import scraper


def test_threat_weights_sum_to_one():
    assert sum(config.THREAT_WEIGHTS.values()) == pytest.approx(1.0)


def test_every_competitor_has_smb_relevance():
    for name in config.COMPETITORS:
        assert name in config.SMB_RELEVANCE


def test_dedupe_keeps_most_credible_source_per_story():
    ranked = config.NEWS_SOURCE_CREDIBILITY_RANK
    top = ranked[0].title()
    arts = [
        {"headline": "Stripe launches new Canadian payments terminal - Random Blog", "source": "Random Blog"},
        {"headline": "Stripe launches new Canadian payments terminal - " + top, "source": top},
        {"headline": "Square cuts fees for small merchants - Other", "source": "Other"},
    ]
    out = news_client.dedupe_articles_by_story(arts)
    assert len(out) == 2
    assert any(a["source"] == top for a in out)


def test_dedupe_respects_max_articles():
    arts = [{"headline": h, "source": "x"} for h in [
        "Stripe unveils stablecoin settlement for merchants",
        "Square reports quarterly earnings beating analyst forecasts",
        "Helcim opens Toronto office expanding customer support team",
        "Clover launches countertop terminal with built-in printer",
    ]]
    assert len(news_client.dedupe_articles_by_story(arts, max_articles=2)) == 2


def test_extractors():
    html = """<html><title> T </title><body><h1>Pricing</h1>
    <p>2.9% + 30c per transaction</p><ul><li>Accept tap to pay on any phone</li></ul>
    <script>var x=1</script></body></html>"""
    soup = BeautifulSoup(html, "html.parser")
    assert scraper.extract_title(soup) == "T"
    assert scraper.extract_headings(soup) == ["Pricing"]
    assert "Accept tap to pay on any phone" in scraper.extract_features(soup)
    text = scraper.content_to_text({"title": "T", "headings": ["Pricing"], "pricing": [], "features": []})
    assert "## HEADINGS" in text


class _Resp:
    def __init__(self, code):
        self.status_code = code
    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


def test_retry_recovers_from_transient_503(monkeypatch):
    calls = iter([_Resp(503), _Resp(200)])
    monkeypatch.setattr(http_utils.requests, "get", lambda *a, **k: next(calls))
    assert http_utils.get_with_retry("http://x", sleep=lambda s: None).status_code == 200


def test_retry_does_not_retry_404(monkeypatch):
    n = {"c": 0}
    def fake(*a, **k):
        n["c"] += 1
        return _Resp(404)
    monkeypatch.setattr(http_utils.requests, "get", fake)
    with pytest.raises(requests.HTTPError):
        http_utils.get_with_retry("http://x", sleep=lambda s: None)
    assert n["c"] == 1


def test_retry_gives_up_after_max_attempts(monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(http_utils.requests, "get", boom)
    with pytest.raises(requests.ConnectionError):
        http_utils.get_with_retry("http://x", sleep=lambda s: None)


def test_rows_to_csv_union_columns_and_none():
    import export_utils
    out = export_utils.rows_to_csv([{"a": 1, "b": None}, {"a": 2, "c": "x,y"}]).decode("utf-8-sig")
    lines = out.strip().splitlines()
    assert lines[0] == "a,b,c"
    assert lines[1] == "1,,"
    assert lines[2] == '2,,"x,y"'


def test_rows_to_csv_empty():
    import export_utils
    assert export_utils.rows_to_csv([]) == b"\xef\xbb\xbf"


def test_cli_summary_and_exit_code():
    import run_scan_cli
    ok = {"competitors_scanned": 8, "website_changes_found": 3, "news_articles_found": 10, "errors": []}
    assert run_scan_cli.exit_code_for(ok) == 0
    assert "**3**" in run_scan_cli.build_summary(ok)
    partial = dict(ok, errors=["Stripe: website scan failed (x)"])
    assert run_scan_cli.exit_code_for(partial) == 0
    names = ["A", "B"]
    total_fail = {"competitors_scanned": 2, "website_changes_found": 0, "news_articles_found": 0,
                  "errors": [f"{n}: website scan failed (x)" for n in names]}
    assert run_scan_cli.exit_code_for(total_fail) == 2
    assert "### Warnings" in run_scan_cli.build_summary(total_fail)


def test_client_is_cached_and_configured(monkeypatch):
    import analyzer
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    analyzer._client_cache.clear()
    c1 = analyzer.get_client()
    assert analyzer.get_client() is c1
    assert c1.max_retries == 4
