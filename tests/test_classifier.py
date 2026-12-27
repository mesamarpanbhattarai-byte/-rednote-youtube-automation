from src.classifier import classify, route


def test_roblox_story_routes_main():
    r = classify("In this town a roblox bacon hair avatar became principal of the school mansion")
    assert (r["channel"], r["style"]) == ("main", "roblox")


def test_roblox_horror_stays_main():
    assert route("roblox vampire town monster horror story") == ("main", "roblox")


def test_funny_ranking_routes_ch2():
    r = classify("Ranking funniest skiing fails countdown top 10 funny crash compilation")
    assert (r["channel"], r["style"]) == ("ch2", "funny")


def test_funny_no_roblox_routes_ch2():
    assert route("funny fail compilationprank laugh slip fell") == ("ch2", "funny")


def test_girls_unrouted():
    r = classify("princess makeup salon cute doll fashion girl")
    assert r["channel"] is None and r["category"] == "girls"


def test_empty_unrouted():
    assert route("") is None
