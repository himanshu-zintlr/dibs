from dataclasses import asdict, dataclass


@dataclass
class Post:
    id: str
    source: str
    url: str
    author: str
    text: str
    created_at: str
    replies: int | None = 0  # None: nobody says
    is_reply: bool = False
    within: str = ""  # "month": posted some time in the last month, exact date unknown
    via: str = ""  # the search that found it

    def to_dict(self):
        return asdict(self)
