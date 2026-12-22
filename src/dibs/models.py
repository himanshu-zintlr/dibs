from dataclasses import asdict, dataclass


@dataclass
class Post:
    id: str
    source: str
    url: str
    author: str
    text: str
    created_at: str
    replies: int = 0
    is_reply: bool = False

    def to_dict(self):
        return asdict(self)
