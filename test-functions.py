import requests

BITRIX_WEBHOOK_URL = 'https://promdelo.bitrix24.ru/rest/63/bpaxrlnugd1unezw/'

def get_deal_custom_fields():
    """
    Получить и вывести список всех пользовательских полей у сущности "Сделка"
    """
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
        if field_type == 'enumeration':
            list_values = field.get('LIST', [])

            print('Значения списка:')

            for item in list_values:
                item_id = item.get('ID', '')
                item_value = item.get('VALUE', '')

                print(f'  ID: {item_id} — {item_value}')

        print('-' * 100)

def get_product_custom_field_id(
        field_name: string
):
    """
    Получить название пользовательского поля и вывести его ID у сущности "Товар"
    """
    response = requests.post(
        f"{BITRIX_WEBHOOK_URL}/catalog.productProperty.list",
        json={
            "select": [
                "id",
                "name",
                "code",
                "iblockId",
                "propertyType"
            ],
            "filter": {
                "name": field_name
            }
        }
    )

    data = response.json()

    print("BITRIX RESPONSE:")
    print(data)

    properties = data.get("result", {}).get("productProperties", [])

    if not properties:
        print(f'Поле "{field_name}" не найдено.')
    else:
        for prop in properties:
            print("========================================")
            print(f"Название:      {prop.get('name')}")
            print(f"ID:             {prop.get('id')}")
            print(f"Code:           {prop.get('code')}")
            print(f"Тип:            {prop.get('propertyType')}")
            print(f"IBlock ID:      {prop.get('iblockId')}")
            print(f"Поле API:       property{prop.get('id')}")
            print("========================================")


def bitrix_call(method, params=None):
    """Выполнить REST-запрос к Bitrix24."""
    url = f"{BITRIX_WEBHOOK_URL}{method}"

    response = requests.post(
        url,
        json=params or {},
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    if "error" in data:
        raise RuntimeError(
            f"Bitrix API error: {data.get('error')} - {data.get('error_description')}"
        )

    return data.get("result")

def get_all_items(method, params):
    """
    Получить все элементы с учетом пагинации Bitrix24.
    Bitrix возвращает максимум 50 элементов за запрос.
    """
    all_items = []
    start = 0

    while True:
        request_params = dict(params)
        request_params["start"] = start

        items = bitrix_call(method, request_params) or []

        all_items.extend(items)

        if len(items) < 50:
            break

        start += 50

    return all_items

def get_company_drive_tree():
    """
    Получить все файлы Общего диска в виде:
    Папка / Подпапка / Файл.pdf | ID: 12345
    """

    # 1. Получаем список доступных хранилищ
    storages = get_all_items(
        "disk.storage.getList",
        {}
    )

    print(f"Найдено хранилищ: {len(storages)}")
    print()

    # 2. Ищем Общий диск
    company_storage = None

    for storage in storages:
        print(
            f"Хранилище: {storage.get('NAME')} | "
            f"ID: {storage.get('ID')} | "
            f"TYPE: {storage.get('ENTITY_TYPE')}"
        )

        if storage.get("ENTITY_TYPE") == "common":
            company_storage = storage

    if not company_storage:
        raise RuntimeError("Общий диск не найден")

    storage_id = int(company_storage["ID"])

    print()
    print(
        f"Используем Общий диск: "
        f"{company_storage['NAME']} | ID: {storage_id}"
    )
    print()

    # 3. Рекурсивно обходим дерево
    result = []

    def walk_folder(folder_id, current_path):
        items = get_all_items(
            "disk.folder.getChildren",
            {
                "id": folder_id
            }
        )

        for item in items:
            item_type = item.get("TYPE")
            name = item.get("NAME")
            item_id = int(item["ID"])

            path = f"{current_path} / {name}" if current_path else name

            if item_type == "folder":
                # Рекурсивно заходим в папку
                walk_folder(item_id, path)

            elif item_type == "file":
                result.append({
                    "path": path,
                    "name": name,
                    "id": item_id,
                })

                print(f"{path} | ID: {item_id}")

    # ROOT_OBJECT_ID — корневая папка Общего диска
    root_folder_id = int(company_storage["ROOT_OBJECT_ID"])

    walk_folder(root_folder_id, "")

    print()
    print(f"Всего файлов: {len(result)}")

    return result

# get_company_drive_tree()