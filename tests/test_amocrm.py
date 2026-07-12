from app.integrations.amocrm import AmoCRMClient


def _lead(field_id, value):
    return {"custom_fields_values": [{"field_id": field_id, "values": [{"value": value}]}]}


def test_extract_field_value_int_id():
    assert AmoCRMClient.extract_field_value(_lead(780443, "Иванов Иван"), 780443) == "Иванов Иван"


def test_extract_field_value_str_id_matches_int_field():
    assert AmoCRMClient.extract_field_value(_lead(780443, "Иванов"), "780443") == "Иванов"


def test_extract_field_value_missing():
    assert AmoCRMClient.extract_field_value(_lead(1, "x"), 2) is None
    assert AmoCRMClient.extract_field_value({}, 1) is None
    assert AmoCRMClient.extract_field_value({"custom_fields_values": []}, 1) is None


def test_extract_field_value_empty_values():
    lead = {"custom_fields_values": [{"field_id": 5, "values": []}]}
    assert AmoCRMClient.extract_field_value(lead, 5) is None
