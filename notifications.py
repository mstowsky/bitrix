import requests

from helpers import bitrix_request, safe_error_message


# =========================================================
# ОТПРАВИТЬ УСПЕШНОЕ УВЕДОМЛЕНИЕ
# =========================================================

def send_deal_calculated_success_notification(
        deal_id: int,
        deal_title: str,
        assigned_by_id: int
) -> bool:
    """
    Отправляет уведомление об успешно обработанной сделке
    ответственному сотруднику в Битрикс24.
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

        response = bitrix_request(
            "POST",
            "im.notify.json",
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

        response.raise_for_status()

        data = response.json()

        if "error" in data:
            print("NOTIFICATION ERROR:")
            print(
                safe_error_message(
                    data.get(
                        "error_description",
                        data.get("error")
                    )
                )
            )
            return False

        print("NOTIFICATION: OK")
        print("Notification ID:", data.get("result"))

        return True

    except requests.RequestException as e:

        print("NOTIFICATION CONNECTION ERROR:")
        print(safe_error_message(e))

        return False

    except ValueError as e:

        print("NOTIFICATION RESPONSE ERROR:")
        print(safe_error_message(e))

        return False

    except Exception as e:

        print("NOTIFICATION UNEXPECTED ERROR:")
        print(safe_error_message(e))

        return False


# =========================================================
# ДОБАВИТЬ КОММЕНТАРИЙ В СДЕЛКУ
# =========================================================

def deal_add_comment(
        deal_id: int,
        comment_text: str
) -> bool:
    """
    Добавляет комментарий в таймлайн сделки Битрикс24.
    """

    try:

        print("========================================")
        print("Adding comment to deal timeline")
        print("Deal ID:", deal_id)
        print("========================================")

        response = bitrix_request(
            "POST",
            "crm.timeline.comment.add.json",
            json={
                "fields": {
                    "ENTITY_ID": deal_id,
                    "ENTITY_TYPE": "deal",
                    "COMMENT": comment_text
                }
            },
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        if "error" in data:
            print("COMMENT ERROR:")
            print(
                safe_error_message(
                    data.get(
                        "error_description",
                        data.get("error")
                    )
                )
            )
            return False

        print("COMMENT: OK")
        print("Comment ID:", data.get("result"))

        return True

    except requests.RequestException as e:

        print("COMMENT CONNECTION ERROR:")
        print(safe_error_message(e))

        return False

    except ValueError as e:

        print("COMMENT RESPONSE ERROR:")
        print(safe_error_message(e))

        return False

    except Exception as e:

        print("COMMENT UNEXPECTED ERROR:")
        print(safe_error_message(e))

        return False
