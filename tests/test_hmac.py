from chronotrace import ChronoTraceKernel, SQLiteStore


def _forge_chain_without_key(events):
    helper = ChronoTraceKernel(key=None)
    prev = "0000000000000000"
    for ev in events:
        ev.state_hash = helper._compute_hash(prev, ev.state_snapshot, ev.action, ev.output_payload)
        prev = ev.state_hash


def test_hmac_key_signs_and_verifies_chain():
    k = ChronoTraceKernel(key="secret-signing-key")
    k.record("main", "agent", "step1", "OK", 1.0, {"q": 1}, {"a": 2}, {"s": 1})
    k.record("main", "agent", "step2", "OK", 2.0, {"q": 2}, {"a": 4}, {"s": 2})
    assert k.verify_integrity("main") is True


def test_wrong_key_rejects_hmac_chain():
    k_signer = ChronoTraceKernel(key="correct-key")
    k_signer.record("main", "agent", "step1", "OK", 1.0, {}, {"ok": True}, {"v": 1})
    k_verifier = ChronoTraceKernel(key="wrong-key")
    k_verifier.branches["main"] = k_signer.branches["main"]
    assert k_verifier.verify_integrity("main") is False


def test_attacker_without_key_cannot_forge_hmac_chain():
    k = ChronoTraceKernel(key="prod-hmac-secret")
    k.record("main", "agent", "auth", "OK", 1.0, {}, {"role": "user"}, {"role": "user"})
    k.record("main", "agent", "exec", "OK", 1.0, {}, {"done": True}, {"role": "user"})
    k.branches["main"][0].state_snapshot["role"] = "admin"
    _forge_chain_without_key(k.branches["main"])
    assert k.verify_integrity("main") is False


def test_unkeyed_chain_can_be_forged_without_secret():
    k = ChronoTraceKernel(key=None)
    k.record("main", "agent", "auth", "OK", 1.0, {}, {"role": "user"}, {"role": "user"})
    k.record("main", "agent", "exec", "OK", 1.0, {}, {"done": True}, {"role": "user"})
    k.branches["main"][0].state_snapshot["role"] = "admin"
    _forge_chain_without_key(k.branches["main"])
    assert k.verify_integrity("main") is True


def test_chronotrace_key_env_var_and_sqlite_reload(monkeypatch, tmp_path):
    db = tmp_path / "hmac.db"
    monkeypatch.setenv("CHRONOTRACE_KEY", "env-secret-key")
    k1 = ChronoTraceKernel(store=SQLiteStore(db))
    k1.record("main", "agent", "step1", "OK", 1.5, {}, {"ok": 1}, {"x": 42})
    k2 = ChronoTraceKernel(store=SQLiteStore(db))
    assert k2.verify_integrity("main") is True
    monkeypatch.delenv("CHRONOTRACE_KEY")
    k_unkeyed = ChronoTraceKernel(store=SQLiteStore(db))
    assert k_unkeyed.verify_integrity("main") is False


def test_empty_env_key_falls_back_to_unkeyed(monkeypatch):
    monkeypatch.setenv("CHRONOTRACE_KEY", "")
    k = ChronoTraceKernel()
    assert k.key is None
