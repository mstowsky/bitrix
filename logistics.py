from decimal import Decimal

from investingcom import investingcom_cnyrub


#  Столбцы C, D, F, H, J, N
def logistics_calculate_prepayment(
        product_quantity: int,
        product_price_cny_per_one: Decimal,
        cnyrub_rate: Decimal,
        exchange_percent: Decimal,
        product_package_weight: Decimal,
        margin: Decimal,
        income_tax: Decimal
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

    # Ячейка E28
    shipment_e28 = Decimal('45')

    # Столбец K=E28*C27, C27 - курс юаня дублируется, брать из одного места?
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

    # print('Final price: ' + str(product_final_price))
    # print('E: ' + str(product_price_cny_total))
    # print('G: ' + str(product_source_price_rub))
    # print('I: ' + str(product_price_rub_after_exchange))
    # print('K: ' + str(shipment_per_1kg))
    # print('L: ' + str(shipment_china_to_izhevsk))
    # print('M: ' + str(purchase_amount_to_suppliers))
    # print('N: ' + str(margin_amount))
    # print('O: ' + str(product_prefinal_price))
    # print('P: ' + str(nds_delta))
    # print('Q: ' + str(income_tax_amount))

    return product_final_price

# Получаем курс CNY/RUB с сайта investing.com
cnyrub_rate = investingcom_cnyrub()

print(logistics_calculate_prepayment(
    product_quantity=5,
    product_price_cny_per_one=Decimal('450'),
    cnyrub_rate=cnyrub_rate,
    exchange_percent=Decimal('0.74'),
    product_package_weight=Decimal('13.5'),
    margin=Decimal('0.14'),
    income_tax=Decimal('0.25')))