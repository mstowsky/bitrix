from decimal import Decimal, InvalidOperation


# =========================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =========================================================

def to_decimal(value, default=Decimal("0")):
    """
    Безопасно преобразует значение в Decimal.

    None и пустая строка -> default.
    """

    if value is None or value == "":
        return default

    try:
        return Decimal(str(value))

    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(
            f"Невозможно преобразовать значение "
            f"'{value}' в Decimal"
        )


def decimal_to_bitrix_price(value):
    """
    Подготавливает Decimal для передачи цены в Bitrix24.

    Цена округляется до 2 знаков после запятой.
    """

    return value.quantize(Decimal("0.01"))
