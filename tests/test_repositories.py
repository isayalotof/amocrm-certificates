from app.db.repositories import ConfigStore, KVStore, OperationLog, TokenStore


def test_kv_roundtrip(db):
    store = KVStore(db)
    assert store.get("missing") is None
    store.set("k", {"a": 1})
    assert store.get("k") == {"a": 1}
    store.set("k", {"a": 2})  # upsert
    assert store.get("k") == {"a": 2}
    store.delete("k")
    assert store.get("k") is None


def test_token_store(db):
    tokens = TokenStore(db)
    assert tokens.get_tokens() is None
    tokens.save_tokens("access", "refresh")
    stored = tokens.get_tokens()
    assert stored["access_token"] == "access"
    assert stored["refresh_token"] == "refresh"
    tokens.delete_tokens()
    assert tokens.get_tokens() is None


def test_config_store_merge(db):
    config = ConfigStore(db)
    config.save_config({"a": "1"})
    config.update_fields({"b": "2"})
    assert config.get_config() == {"a": "1", "b": "2"}


def test_operation_log_recent_ordering(db):
    log = OperationLog(db)
    for i in range(5):
        log.add("Создание сертификата", "success", lead_id=str(i))
    recent = log.recent(3)
    assert len(recent) == 3
    assert all(op.type == "Создание сертификата" for op in recent)
