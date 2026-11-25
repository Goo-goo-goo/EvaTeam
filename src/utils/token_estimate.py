import tiktoken

ENCODING = tiktoken.get_encoding("cl100k_base")

def estimate_tokens(text: str) -> int:
    return len(ENCODING.encode(text))
