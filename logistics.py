from decimal import Decimal
from investingcom import investingcom_cnyrub


def logistics_calculate_prepayment():
    product_quantity = 5                            # Столбец C
    product_price_cny_per_one = Decimal('450')    # Столбец D
    product_price_cny_total = (                     # Столбец E
            product_quantity *
            product_price_cny_per_one
    )
    cnyrub_rate = Decimal(investingcom_cnyrub())  # Decimal('13.91')             # Столбец F
    product_source_price_rub = (                    # Столбец G
            product_price_cny_total *
            cnyrub_rate)
    exchange_percent = Decimal('0.74')              # Столбец H
    product_price_rub_after_exchange = (            # Столбец I
            product_source_price_rub /
            exchange_percent -
            product_source_price_rub
    )
    product_package_weight = Decimal('13.5')                     # Столбец J

    shipment_e28 = Decimal('45')                    # Ячейка E28 - откуда берутся данные?
    shipment_per_1kg = (                            # Столбец K=E28*C27, C27 - курс юаня дублируется, брать из одного места?
            shipment_e28 *
            cnyrub_rate
    )

    shipment_china_to_izhevsk = (                   # Столбец L
            shipment_per_1kg *
            product_package_weight
    )
    purchase_amount_to_suppliers = (                # Столбец M
            product_price_rub_after_exchange +
            product_source_price_rub +
            shipment_china_to_izhevsk
    )
    margin = Decimal('0.14')                        # Ячейка N3 - Наценка
    margin_amount = (                               # Столбец N
            purchase_amount_to_suppliers *
            margin
    )
    product_prefinal_price = (                      # Столбец O
            purchase_amount_to_suppliers +
            margin_amount
    )
    nds_delta = (                                   # Столбец P - числа 122 и 22 это что?
            product_prefinal_price / 122 * 22 -
            purchase_amount_to_suppliers / 122 * 22
    )
    income_tax = Decimal('0.25')                    # Налог на прибыль
    income_tax_amount = (                           # Столбец Q
            margin_amount *
            income_tax
    )

    product_final_price = (                         # Столбец R
            product_prefinal_price +
            nds_delta +
            income_tax_amount
    )

    print('Final price: ' + str(product_final_price))
    print('E: ' + str(product_price_cny_total))
    print('F: ' + str(cnyrub_rate))
    print('G: ' + str(product_source_price_rub))
    print('I: ' + str(product_price_rub_after_exchange))
    print('K: ' + str(shipment_per_1kg))
    print('L: ' + str(shipment_china_to_izhevsk))
    print('M: ' + str(purchase_amount_to_suppliers))
    print('N: ' + str(margin_amount))
    print('O: ' + str(product_prefinal_price))
    print('P: ' + str(nds_delta))
    print('Q: ' + str(income_tax_amount))

    return round(product_final_price, 2)

logistics_calculate_prepayment()