import requests

BITRIX_WEBHOOK_URL = 'https://promdelo.bitrix24.ru/rest/63/bpaxrlnugd1unezw/'

def get_deal_custom_fields():
    url = f'{BITRIX_WEBHOOK_URL}crm.deal.userfield.list.json'

    response = requests.get(url)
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

        # На всякий случай оставляем только UF_CRM_ поля
        if not code.startswith('UF_CRM_'):
            continue

        name = field.get('EDIT_FORM_LABEL') or field.get('LIST_COLUMN_LABEL') or ''
        field_type = field.get('USER_TYPE_ID', '')

        print(f'Код:    {code}')
        print(f'Название: {name}')
        print(f'Тип:    {field_type}')
        print('-' * 100)

get_deal_custom_fields()