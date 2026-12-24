import logging
from dotenv import load_dotenv
from pathlib import Path
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

from motor.motor_asyncio import AsyncIOMotorClient

client = AsyncIOMotorClient(os.environ['MONGO_URL'])
db = client[os.environ['DB_NAME']]


async def ensure_index(coll: str, keys, **options) -> None:
    """Make sure an index is there. One that can't be made (two old records share what should be unique) is an error in the log, not an app
    that won't start."""
    try:
        await db[coll].create_index(keys, **options)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).error("Index on %s %s wasn't made: %s", coll, keys, e)
