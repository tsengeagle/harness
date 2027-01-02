from app import logger


def notify(send):
    try:
        send()
    except Exception as error:
        logger.error('通知失敗：%s', type(error).__name__)
