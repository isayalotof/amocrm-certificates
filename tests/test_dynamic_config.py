from app.core.dynamic_config import DynamicConfig
from app.core.settings import Settings
from app.db.repositories import ConfigStore


def _make(db, **env):
    settings = Settings(secret_key="s", admin_password="p", **env)
    store = ConfigStore(db)
    return DynamicConfig(store, settings, cache_ttl=0), store


def test_env_fallback(db):
    config, _ = _make(db, subdomain="from-env")
    assert config.get("subdomain") == "from-env"


def test_db_wins_over_env(db):
    config, store = _make(db, subdomain="from-env")
    store.save_config({"subdomain": "from-db"})
    config.invalidate()
    assert config.get("subdomain") == "from-db"


def test_default_when_missing(db):
    config, _ = _make(db)
    assert config.get("unknown_key", "fallback") == "fallback"


def test_set_fields_invalidates_cache(db):
    config, _ = _make(db)
    config.set_fields({"doc_id": "99"})
    assert config.get("doc_id") == "99"


def test_uppercase_key_maps_to_settings(db):
    config, _ = _make(db)
    assert config.get("ADMIN_USERNAME") == "admin"
