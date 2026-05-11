import os
from pymongo import MongoClient


def get_db():
    mongo_uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
    db_name = os.environ.get("MONGO_DB", "nedvijimost")
    client = MongoClient(mongo_uri)
    return client[db_name]

