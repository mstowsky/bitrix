
from decimal import Decimal


def logistics_calculate(
        product_quantity: Decimal,
        product_price_cny_per_one: Decimal,
        cnyrub_rate: Decimal,
        exchange_percent: Decimal,
        product_package_weight: Decimal,
        shipment_per_1kg_cny: Decimal,
        margin: Decimal,
        shipment_price_rf: Decimal,
        product_positions_count: int,
        is_post_payment: bool = False
):
    # =========================================================
    # ПРОВЕРКА ЦЕНЫ
    #
    # Позиции без цены, с пустой ценой или нулевой ценой
    # не участвуют в расчёте.
    # =========================================================

    if product_price_cny_per_one is None:
        return Decimal("0"), Decimal("0")

    if (
            isinstance(product_price_cny_per_one, str)
            and not product_price_cny_per_one.strip()
    ):
        return Decimal("0"), Decimal("0")

    product_price_cny_per_one = Decimal(
        str(product_price_cny_per_one)
    )

    if product_price_cny_per_one == 0:
        return Decimal("0"), Decimal("0")

    # =========================================================
    # ПРОВЕРКА КОЛИЧЕСТВА ПОЗИЦИЙ
    # =========================================================

    if product_positions_count <= 0:
        raise ValueError(
            "Количество рассчитываемых товарных позиций "
            "должно быть больше нуля"
        )

    # =========================================================
    # Столбец E
    # =========================================================

    product_price_cny_total = (
        product_quantity *
        product_price_cny_per_one
    )

    # =========================================================
    # Столбец G
    # =========================================================

    product_source_price_rub = (
        product_price_cny_total *
        cnyrub_rate
    )

    # =========================================================
    # Столбец I
    # =========================================================

    product_price_rub_after_exchange = (
        product_source_price_rub /
        exchange_percent -
        product_source_price_rub
    )

    # =========================================================
    # Столбец K
    # =========================================================

    shipment_per_1kg_rub = (
        shipment_per_1kg_cny *
        cnyrub_rate
    )

    # =========================================================
    # Столбец L
    # =========================================================

    shipment_china_to_izhevsk = (
        shipment_per_1kg_rub *
        product_package_weight
    )

    # =========================================================
    # Столбец M
    # =========================================================

    purchase_amount_to_suppliers = (
        product_price_rub_after_exchange +
        product_source_price_rub +
        shipment_china_to_izhevsk
    )

    # =========================================================
    # Столбец N
    # =========================================================

    margin_amount = (
        purchase_amount_to_suppliers *
        margin
    )

    # =========================================================
    # Столбец O
    # =========================================================

    product_prefinal_price = (
        purchase_amount_to_suppliers +
        margin_amount
    )

    # =========================================================
    # Столбец P
    # =========================================================

    nds_delta = (
        product_prefinal_price /
        Decimal("122") *
        Decimal("22")
        -
        purchase_amount_to_suppliers /
        Decimal("122") *
        Decimal("22")
    )

    # =========================================================
    # Столбец Q
    # =========================================================

    income_tax = Decimal("0.25")

    income_tax_amount = (
        margin_amount *
        income_tax
    )

    # =========================================================
    # СТОИМОСТЬ ДОСТАВКИ ПО РФ
    #
    # Делим стоимость доставки только на те позиции,
    # которые действительно участвуют в пересчёте.
    # =========================================================

    shipment_price_rf_per_position = (
        shipment_price_rf /
        Decimal(product_positions_count)
    )

    # =========================================================
    # Столбец R
    #
    # Финальная стоимость товара,
    # включая доставку по РФ.
    #
    # НИКАКОГО ОКРУГЛЕНИЯ.
    # =========================================================

    product_final_price = (
        product_prefinal_price +
        nds_delta +
        income_tax_amount +
        shipment_price_rf_per_position
    )

    # =========================================================
    # DEBUG
    # =========================================================

    print(
        "========== LOGISTICS CALCULATION DEBUG: ==========",
        flush=True
    )

    print(
        f"Final price TOTAL: {product_final_price}",
        flush=True
    )

    print(
        f"E product_price_cny_total: "
        f"{product_price_cny_total}",
        flush=True
    )

    print(
        f"G product_source_price_rub: "
        f"{product_source_price_rub}",
        flush=True
    )

    print(
        f"I product_price_rub_after_exchange: "
        f"{product_price_rub_after_exchange}",
        flush=True
    )

    print(
        f"K shipment_per_1kg_rub: "
        f"{shipment_per_1kg_rub}",
        flush=True
    )

    print(
        f"L shipment_china_to_izhevsk: "
        f"{shipment_china_to_izhevsk}",
        flush=True
    )

    print(
        f"M purchase_amount_to_suppliers: "
        f"{purchase_amount_to_suppliers}",
        flush=True
    )

    print(
        f"N margin_amount: "
        f"{margin_amount}",
        flush=True
    )

    print(
        f"O product_prefinal_price: "
        f"{product_prefinal_price}",
        flush=True
    )

    print(
        f"P nds_delta: "
        f"{nds_delta}",
        flush=True
    )

    print(
        f"Q income_tax_amount: "
        f"{income_tax_amount}",
        flush=True
    )

    print(
        f"RF shipment TOTAL: "
        f"{shipment_price_rf}",
        flush=True
    )

    print(
        f"RF shipment PER POSITION: "
        f"{shipment_price_rf_per_position}",
        flush=True
    )

    print(
        f"Calculated product positions: "
        f"{product_positions_count}",
        flush=True
    )

    print("=================================================", flush=True)

    # =========================================================
    # ПРЕДОПЛАТА
    # =========================================================

    if not is_post_payment:
        return product_final_price, margin_amount

    # =========================================================
    # ПОСТОПЛАТА
    # =========================================================

    # Процент кредита
    credit_percent = Decimal("0.25")

    # Количество дней доставки
    shipment_days_count = Decimal("60")

    # Стоимость кредита
    credit_amount = (
        purchase_amount_to_suppliers *
        credit_percent /
        Decimal("365") *
        shipment_days_count
    )

    # Конечная цена товара с постоплатой
    product_final_price_post_payment = (
        product_final_price +
        credit_amount
    )

    return product_final_price_post_payment, margin_amount
