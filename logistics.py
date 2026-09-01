from decimal import Decimal, ROUND_HALF_UP

FOUR_PLACES = Decimal("0.0001")


def round_4(value):
    return value.quantize(
        FOUR_PLACES,
        rounding=ROUND_HALF_UP
    )


def logistics_calculate_prepayment(
        product_quantity: int,
        product_price_cny_per_one: Decimal,
        cnyrub_rate: Decimal,
        exchange_percent: Decimal,
        product_package_weight: Decimal,
        margin: Decimal
):
    # Столбец E
    product_price_cny_total = round_4(
        product_quantity *
        product_price_cny_per_one
    )

    # Столбец G
    product_source_price_rub = round_4(
        product_price_cny_total *
        cnyrub_rate
    )

    # Столбец I
    product_price_rub_after_exchange = round_4(
        product_source_price_rub /
        exchange_percent -
        product_source_price_rub
    )

    # Ячейка E28
    shipment_e28 = Decimal("45")

    # Столбец K
    shipment_per_1kg_rub = round_4(
        shipment_e28 *
        cnyrub_rate
    )

    # Столбец L
    shipment_china_to_izhevsk = round_4(
        shipment_per_1kg_rub *
        product_package_weight
    )

    # Столбец M
    purchase_amount_to_suppliers = round_4(
        product_price_rub_after_exchange +
        product_source_price_rub +
        shipment_china_to_izhevsk
    )

    # Столбец N
    margin_amount = round_4(
        purchase_amount_to_suppliers *
        margin
    )

    # Столбец O
    product_prefinal_price = round_4(
        purchase_amount_to_suppliers +
        margin_amount
    )

    # Столбец P
    nds_delta = round_4(
        product_prefinal_price /
        Decimal("122") *
        Decimal("22")
        -
        purchase_amount_to_suppliers /
        Decimal("122") *
        Decimal("22")
    )

    # Столбец Q
    income_tax = Decimal("0.25")

    income_tax_amount = round_4(
        margin_amount *
        income_tax
    )

    # Столбец R
    product_final_price = round_4(
        product_prefinal_price +
        nds_delta +
        income_tax_amount
    )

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
    print("=================================================", flush=True)

    return product_final_price
