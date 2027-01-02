from app.extensions.mongodb import mongo


def count(env):
    return mongo.db['inventory'].count_documents({'environment': env})
