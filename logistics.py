from decimal import Decimal


#  Столбцы C, D, F, H, J, N
def logistics_calculate_prepayment(
        product_quantity: int,
        product_price_cny_per_one: Decimal,
        cnyrub_rate: Decimal,
        exchange_percent: Decimal,
        product_package_weight: Decimal,
        margin: Decimal
):
    # Столбец E
    product_price_cny_total = (
            product_quantity *
            product_price_cny_per_one
    )

    # Столбец G
    product_source_price_rub = (
            product_price_cny_total *
            cnyrub_rate
    )

    # Столбец I
    product_price_rub_after_exchange = (
            product_source_price_rub /
            exchange_percent -
            product_source_price_rub
    )

    # Ячейка E28 - откуда данные?
    shipment_e28 = Decimal('45')

    # Столбец K=E28 * курс юаня
    shipment_per_1kg_rub = (
            shipment_e28 *
            cnyrub_rate
    )

    # Столбец L
    shipment_china_to_izhevsk = (
            shipment_per_1kg_rub *
            product_package_weight
    )

    # Столбец M
    purchase_amount_to_suppliers = (
            product_price_rub_after_exchange +
            product_source_price_rub +
            shipment_china_to_izhevsk
    )

    # Столбец N
    margin_amount = (
            purchase_amount_to_suppliers *
            margin
    )

    # Столбец O
    product_prefinal_price = (
            purchase_amount_to_suppliers +
            margin_amount
    )

    # Столбец P - числа 122 и 22 это что?
    nds_delta = (
            product_prefinal_price / 122 * 22 -
            purchase_amount_to_suppliers / 122 * 22
    )

    # Столбец Q
    income_tax = Decimal('0.25')
    income_tax_amount = (
            margin_amount *
            income_tax
    )

    # Столбец R
    product_final_price = (
            product_prefinal_price +
            nds_delta +
            income_tax_amount
    )

    print("========== LOGISTICS CALCULATION BEDUG: ==========", flush=True)
    print(f"Final price: {product_final_price}", flush=True)
    print(f"E product_price_cny_total: {product_price_cny_total}", flush=True)
    print(f"G product_source_price_rub: {product_source_price_rub}", flush=True)
    print(f"I product_price_rub_after_exchange: {product_price_rub_after_exchange}", flush=True)
    print(f"K shipment_per_1kg_rub: {shipment_per_1kg_rub}", flush=True)
    print(f"L shipment_china_to_izhevsk: {shipment_china_to_izhevsk}", flush=True)
    print(f"M purchase_amount_to_suppliers: {purchase_amount_to_suppliers}", flush=True)
    print(f"N margin_amount: {margin_amount}", flush=True)
    print(f"O product_prefinal_price: {product_prefinal_price}", flush=True)
    print(f"P nds_delta: {nds_delta}", flush=True)
    print(f"Q income_tax_amount: {income_tax_amount}", flush=True)
    print("============================================", flush=True)

    return product_final_price