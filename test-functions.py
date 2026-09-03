import requests

BITRIX_WEBHOOK_URL = 'https://promdelo.bitrix24.ru/rest/63/bpaxrlnugd1unezw/'

def get_deal_custom_fields():
    url = f'{BITRIX_WEBHOOK_URL}crm.deal.userfield.list.json'

    params = {
        'filter[LANG]': 'ru'
    }

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()

    if 'error' in data:
        print('Ошибка Bitrix24:')
        print(data)
        return

    fields = data.get('result', [])

    print(f'Найдено пользовательских полей: {len(fields)}')
    print('-' * 100)

    for field in fields:
        code = field.get('FIELD_NAME', '')

        if not code.startswith('UF_CRM_'):
            continue

        name = field.get('EDIT_FORM_LABEL', '[без названия]')
        field_type = field.get('USER_TYPE_ID', '')

        print(f'Код:      {code}')
        print(f'Название: {name}')
        print(f'Тип:      {field_type}')

        # Если поле является списком
        # if field_type == 'enumeration':
        #     enum_values = field.get('ENUM', [])
        #
        #     print('Значения списка:')
        #
        #     for enum_value in enum_values:
        #         enum_id = enum_value.get('ID', '')
        #         enum_name = enum_value.get('VALUE', '')
        #
        #         print(f'  ID: {enum_id} — {enum_name}')

        print('-' * 100)

get_deal_custom_fields()