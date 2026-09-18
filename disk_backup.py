import requests
import os

from helpers import bitrix_call

def download_bitrix_file(file_id, destination_folder):
    """
    Скачать файл из Битрикс24 по ID и сохранить его
    в указанную папку с оригинальным именем.

    :param file_id: ID файла в Битрикс24
    :param destination_folder: папка для сохранения файла
    """

    # 1. Получаем информацию о файле
    file_info = bitrix_call(
        "disk.file.get",
        {
            "id": file_id
        }
    )

    if not file_info:
        raise RuntimeError(f"Файл с ID {file_id} не найден")

    file_name = file_info.get("NAME")
    download_url = file_info.get("DOWNLOAD_URL")

    print(f"Файл: {file_name}")
    print(f"ID: {file_id}")
    print(f"DOWNLOAD_URL: {download_url}")

    if not file_name:
        raise RuntimeError("Битрикс не вернул имя файла")

    if not download_url:
        raise RuntimeError("Битрикс не вернул DOWNLOAD_URL")

    # 2. Создаём папку, если её нет
    os.makedirs(destination_folder, exist_ok=True)

    # 3. Формируем полный путь:
    #    destination_folder + оригинальное имя файла
    destination_path = os.path.join(
        destination_folder,
        file_name
    )

    # 4. Скачиваем файл
    response = requests.get(
        download_url,
        timeout=120
    )

    response.raise_for_status()

    # 5. Сохраняем файл
    with open(destination_path, "wb") as file:
        file.write(response.content)

    print()
    print("Файл успешно скачан:")
    print(destination_path)
    print(f"Размер: {len(response.content):,} байт")

    return destination_path

if __name__ == "__main__":
    """ Сохраняем файл 'Отдел снабжения/Поставщики.xlsx' (его ID:31457) """
    download_bitrix_file(
        file_id=31457,
        destination_folder=r"bitrix_disk_backup"
    )