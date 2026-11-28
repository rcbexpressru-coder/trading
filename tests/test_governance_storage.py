from vxnqr.storage import MarketStore


def test_hypotheses_and_decisions_are_persisted(tmp_path):
    store=MarketStore(tmp_path/"gov.db")
    record={"id":"h1","version":1,"title":"test","hypothesis":"x rises","rationale":"why",
      "falsification":"x falls","dataset":"public","horizon":"1h","cost_assumptions":"10bps",
      "created_at":"2026-01-01T00:00:00Z","updated_at":"2026-01-01T00:00:00Z"}
    store.register_hypothesis(record); store.register_hypothesis(record)
    assert len(store.research_hypotheses())==1
    store.record_research_decision("h1",1,"NOT_ELIGIBLE",{"failed":["oos"]})
    assert store.research_decisions().iloc[0]["evidence"]["failed"]==["oos"]
