from app.services import inventory_source


def checks():
    return inventory_source.list_checks()
