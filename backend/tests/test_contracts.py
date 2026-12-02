import pytest
from pydantic import ValidationError

from app.contracts import Details, ProductSearch, origin_of


def test_tool_scope_is_server_only():
    with pytest.raises(ValidationError):
        Details(id="one", tenant="another")


def test_product_filters_are_typed():
    with pytest.raises(ValidationError):
        ProductSearch(max_price_minor="8000")


def test_product_link_scheme():
    with pytest.raises(ValueError):
        origin_of("javascript:alert(1)")
