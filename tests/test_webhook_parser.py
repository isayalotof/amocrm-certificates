from app.services.webhook_parser import extract_lead_id


def test_form_encoded_add():
    assert extract_lead_id({"leads[add][0][id]": "12345"}) == "12345"


def test_form_encoded_status():
    assert extract_lead_id({"leads[status][0][id]": 777}) == "777"


def test_nested_json():
    assert extract_lead_id({"leads": {"add": [{"id": 42}]}}) == "42"


def test_nested_json_status_event():
    assert extract_lead_id({"leads": {"status": [{"id": "9"}]}}) == "9"


def test_missing_lead():
    assert extract_lead_id({}) is None
    assert extract_lead_id({"contacts[add][0][id]": "1"}) is None
    assert extract_lead_id({"leads": {"add": []}}) is None


def test_non_dict_payload():
    assert extract_lead_id(None) is None
    assert extract_lead_id([1, 2]) is None
