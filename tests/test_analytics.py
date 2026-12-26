from src.analytics import analyze_retention, build_retention_prompt, fetch_retention_rows, find_dropoffs
from src.rewrite import ScriptSegment


def test_find_dropoffs_detects_big_drops():
    rows = [(0.0, 1.0), (0.1, 0.95), (0.2, 0.70), (0.3, 0.68), (0.5, 0.40)]
    drops = find_dropoffs(rows, min_drop=0.07)
    ratios = [round(d["at_ratio"], 2) for d in drops]
    assert ratios == [0.2, 0.5]


def test_find_dropoffs_ignores_small_declines():
    rows = [(0.0, 1.0), (0.1, 0.98), (0.2, 0.96)]
    assert find_dropoffs(rows) == []


def test_retention_prompt_maps_dropoff_to_script_line():
    script = [ScriptSegment(0, 30, "opening hook"), ScriptSegment(30, 32, "boring middle part"), ScriptSegment(32, 60, "climax")]
    rows = [(0.0, 1.0), (0.5, 0.6), (0.55, 0.3)]
    prompt = build_retention_prompt("My Video", 60, script, rows)
    assert "31" in prompt or "33" in prompt or "32" in prompt  # dropoff mapped to seconds
    assert "boring middle part" in prompt
    assert "drop" in prompt.lower()


class FakeQuery:
    def execute(self):
        return {"rows": [[0.0, 1.0], [0.25, 0.8], [0.3, 0.55], [1.0, 0.2]]}


class FakeReports:
    def query(self, **kw):
        self.kw = kw
        return FakeQuery()


class FakeService:
    def __init__(self):
        self._reports = FakeReports()

    def reports(self):
        return self._reports


def test_fetch_retention_rows_parses_api_response():
    svc = FakeService()
    rows = fetch_retention_rows(svc, "vid123", "2026-12-01", "2026-12-26")
    assert rows == [(0.0, 1.0), (0.25, 0.8), (0.3, 0.55), (1.0, 0.2)]
    assert "vid123" in svc.reports().kw["filters"]


def test_analyze_retention_uses_first_working_provider():
    svc = FakeService()
    script = [ScriptSegment(0, 30, "opening"), ScriptSegment(30, 32, "middle"), ScriptSegment(32, 60, "end")]

    def fake_provider(prompt):
        assert "My Video" in prompt
        return "Viewers left at the boring middle. Fix: add pattern interrupt at 30s."

    report = analyze_retention(svc, "vid123", "My Video", 60, script, [fake_provider], "2026-12-01", "2026-12-26")
    assert report["dropoffs"]
    assert "pattern interrupt" in report["analysis"]
