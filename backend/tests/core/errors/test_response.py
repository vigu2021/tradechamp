from fastapi import FastAPI

from app.core.errors.codes import all_error_codes


def test_the_schema_lists_every_error_code_once(api: FastAPI) -> None:
    code_schema = api.openapi()["components"]["schemas"]["ErrorDetail"]["properties"]["code"]

    assert code_schema["type"] == "string"
    assert code_schema["enum"] == sorted(set(all_error_codes()))
