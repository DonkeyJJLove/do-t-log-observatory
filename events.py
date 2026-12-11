"""One log message -> a coarse operation and an irreversible template bucket."""
import re
import zlib
from functools import lru_cache

# Ordered because e.g. unsuccessful reads are also evidence of a failure.
ROOTS = (b"fail|exception|panic|fatal", b"error|invalid|corrupt|fault",
         b"warn|retry|timeout", b"delet|remov|terminat", b"replic|copied",
         b"receiv|incoming", b"send|sent|transmit", b"read|fetch", b"writ|stor",
         b"allocat|reserv", b"finish|complet|success", b"start|creat|launch",
         b"connect|attach", b"check|verif|valid", b"update|change")
ACTION = re.compile(b"|".join(b"("+term+b")" for term in ROOTS))
VARIABLE = re.compile(rb"(?:/[^\s]+|[a-z0-9_.-]*[0-9][a-z0-9_.:-]*)")
WORDS = re.compile(rb"[a-z]+")


@lru_cache(maxsize=16384)
def bucket(normalized):
    match = ACTION.search(normalized)
    action = match.lastindex if match else 0
    return 1 + 128 * action + (zlib.crc32(normalized) % 128)


def encode(message):
    words = WORDS.findall(VARIABLE.sub(b" ", message.lower()))
    return bucket(b" ".join(words[:32]))
