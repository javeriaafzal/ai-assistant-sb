from app.contracts import Product, ProductSearch
from app.repository import matches


def test_filters_fail_closed():
    product = Product(id="test", name="Chocolate Cake", category="cake", price_minor=7200,
                      url="http://localhost/#test", attributes={"servings": 16})
    assert matches(product, ProductSearch(category="cakes", max_price_minor=8000,
                                          minimum_attributes={"servings": 15}))
    assert not matches(product, ProductSearch(max_price_minor=7100))
    assert not matches(product, ProductSearch(attributes={"unsupported": True}))
    assert not matches(product, ProductSearch(minimum_attributes={"servings": 17}))
