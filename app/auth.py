import os
import time

import jwt
from dotenv import load_dotenv

load_dotenv()
SECRET = os.environ["JWT_SECRET"]


def issue_token(user_id: int) -> str:
    return jwt.encode({"sub": str(user_id), "iat": int(time.time())},
                      SECRET, algorithm="HS256")


def user_id_from_token(token: str) -> int:
    return int(jwt.decode(token, SECRET, algorithms=["HS256"])["sub"])