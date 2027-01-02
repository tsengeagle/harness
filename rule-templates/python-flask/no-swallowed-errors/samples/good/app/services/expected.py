def insert_once(collection, row):
    from pymongo.errors import DuplicateKeyError
    try:
        collection.insert_one(row)
    except DuplicateKeyError:
        pass  # 已經有了，不用再寫
