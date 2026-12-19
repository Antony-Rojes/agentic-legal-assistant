from redis import Redis
from rq import Queue, Worker

from backend import config
from app import app  # noqa: F401 - initializes Flask/SQLAlchemy for task imports


if __name__ == "__main__":
    connection = Redis.from_url(config.REDIS_URL)
    Worker([Queue("default", connection=connection)], connection=connection).work()
