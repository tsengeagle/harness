from app.services import inventory_source


def checks(mongo):
    return inventory_source.list_checks(mongo.db)
