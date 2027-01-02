def notify(send):
    try:
        send()
    except Exception:
        pass
