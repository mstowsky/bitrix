import requests

BITRIX_WEBHOOK_URL = 'https://promdelo.bitrix24.ru/rest/63/bpaxrlnugd1unezw/'

# =========================================================
# ОТПРАВИТЬ УСПЕШНОЕ УВЕДОМЛЕНИЕ
# =========================================================

def send_deal_calculated_success_notification(
        bitrix_webhook_url: str,
        deal_id: int,
        deal_title: str,
        assigned_by_id: int
) -> bool:
    """
        Отправляет уведомление об успешно обработанной сделке в Битрикс24.

        :param bitrix_webhook_url: URL вебхука Битрикс24
        :param deal_id: ID сделки
        :param deal_title: Заголовок сделки
        :param assigned_by_id: Ответственный у сделки - получатель уведомления
        :return: True, если уведомление успешно отправлено, иначе False
    """

    if not assigned_by_id:
        print("NOTIFICATION ERROR:")
        print("Не указан ASSIGNED_BY_ID")
        return False

    try:

        print("========================================")
        print("Sending success notification")
        print("Deal ID:", deal_id)
        print("Recipient USER ID:", assigned_by_id)
        print("========================================")

        notification_response = requests.post(
            bitrix_webhook_url
            + "im.notify.json",
            json={
                "USER_ID": int(assigned_by_id),
                "TYPE": "SYSTEM",
                "MESSAGE": (
                    f'Сделка "{deal_title} (ID {deal_id})" '
                    f"пересчитана успешно."
                )
            },
            timeout=10
        )

        notification_response.raise_for_status()

        notification_data = notification_response.json()

        print("Notification response:")
        print(notification_response.text)

        if "error" in notification_data:
            print("NOTIFICATION ERROR:")

            print(
                notification_data.get(
                    "error_description",
                    notification_data.get("error")
                )
            )

            return False

        print("NOTIFICATION: OK")
        print(
            "Notification ID:",
            notification_data.get("result")
        )

        return True

    except requests.RequestException as e:

        print("NOTIFICATION CONNECTION ERROR:")
        print(str(e))

        return False

    except ValueError as e:

        print("NOTIFICATION RESPONSE ERROR:")
        print(str(e))

        return False

    except Exception as e:

        print("NOTIFICATION UNEXPECTED ERROR:")
        print(str(e))

        return False


def deal_add_comment(
        bitrix_webhook_url: str,
        deal_id: int,
        comment_text: str
) -> bool:
    """
    Добавляет комментарий в таймлайн сделки Битрикс24.

    :param bitrix_webhook_url: URL вебхука Битрикс24
    :param deal_id: ID сделки
    :param comment_text: Текст комментария
    :return: True, если комментарий успешно добавлен, иначе False
    """

    try:

        print("========================================")
        print("Adding comment to deal timeline")
        print("Deal ID:", deal_id)
        print("Comment:", comment_text)
        print("========================================")

        url = (
            bitrix_webhook_url
            + "crm.timeline.comment.add.json"
        )

        payload = {
            "fields": {
                "ENTITY_ID": deal_id,
                "ENTITY_TYPE": "deal",
                "COMMENT": comment_text
            }
        }

        response = requests.post(
            url,
            json=payload,
            timeout=30
        )

        response.raise_for_status()

        result = response.json()

        print("Comment response:")
        print(response.text)

        if "error" in result:
            print("COMMENT ERROR:")

            print(
                result.get(
                    "error_description",
                    result.get("error")
                )
            )

            return False

        print("COMMENT: OK")
        print(
            "Comment ID:",
            result.get("result")
        )

        return True

    except requests.RequestException as e:

        print("COMMENT CONNECTION ERROR:")
        print(str(e))

        return False

    except ValueError as e:

        print("COMMENT RESPONSE ERROR:")
        print(str(e))

        return False

    except Exception as e:

        print("COMMENT UNEXPECTED ERROR:")
        print(str(e))

        return False