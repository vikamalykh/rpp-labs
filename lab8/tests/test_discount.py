import pytest

from app.discount import final_price


#проверяем сумму заказа до порога скидки и на его границе
@pytest.mark.parametrize(
    "amount, expected",
    [(1000, 1000), (4999, 4999), (5000, 4750)],
)
def test_final_price(amount: int, expected: int) -> None:
    assert final_price(amount) == expected


#проверяем ошибку для нулевой и отрицательной суммы
@pytest.mark.parametrize("amount", [0, -1])
def test_invalid_amount(amount: int) -> None:
    with pytest.raises(ValueError):
        final_price(amount)
