from . import bluesky, hackernews, stackexchange

SOURCES = {"hackernews": hackernews.search, "bluesky": bluesky.search, "stackexchange": stackexchange.search}
