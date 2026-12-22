"""Decide whether the author is asking to buy, or is selling, hiring or just talking.

Free, offline and explainable: every verdict carries the phrases that caused it.
"""
import re
from dataclasses import dataclass, field

I = re.IGNORECASE
THING = r"(?:[\w'’/+.&-]+[ ,]+){0,7}?"
NOUN = (r"(?:tools?|software|apps?|platforms?|vendors?|providers?|suppliers?|agency|agencies|freelancers?|consultants?|"
        r"contractors?|CRMs?|SaaS|services?|solutions?|partners?|database|alternatives?|replacements?|hosts?|system)\b")

ASKS = {
    "asks for recommendations": rf"\b(?:can|could|does|would|do)?\s*(?:any ?(?:one|body)|you|y['’]?all|folks)\b[^.?!\n]{{0,40}}\b(?:recommend|suggest|recommendations?|recs|suggestions?)\b(?=[^.!\n]*(?:\?|$|\n|\.))",
    "any recommendations": r"\b(?:any|got|need|looking for|seeking|after)\s+(?:good\s+|\w+\s+)?(?:recommendations|recs|suggestions)\b",
    "is looking for": rf"\b(?:I['’]?m|I am|we['’]?re|we are|I['’]ve been|I have been|we['’]ve been|(?:is|are))\s+(?:\w+\s+){{0,2}}(?:looking|searching|hunting|in the market)\s+(?:for|to find)\s+{THING}{NOUN}",
    "opens with looking for": rf"^\W*(?:hi|hey|hello)?[^.!?\n]{{0,25}}\b(?:looking for|in search of|seeking|(?:I|we) need)\s+{THING}{NOUN}",
    "asks for alternatives": r"\b(?:any|what are)\s+(?:\w+\s+){0,2}alternatives?\s+to\b[^.!\n]*\?",
    "invites bids": r"\b(?:we|our (?:team|agency|company))\b[^.\n]{0,60}\b(?:RFP|request for proposals|seeking (?:bids|proposals|quotes))\b|\bis seeking qualified bidders\b",
    "asks what others use": r"\b(?:what|which)\s+(?:[\w/]+\s+){0,5}?(?:do|are|would|should)\s+(?:you|y['’]?all|people|folks|we|I)\s+(?:guys\s+|all\s+)?(?:use|using|pick|choose|recommend)\b[^.!\n]*\?",
    "asks which is best": rf"\b(?:what(?:['’]?s| is| are)|which(?: \w+){{0,2}} (?:is|are))\s+(?:the\s+)?(?:a\s+)?(?:best|better|good|simplest)\b[^.!\n]{{0,120}}\?|^(?:Ask HN:\s*)?(?:the )?best {THING}{NOUN}[^.!\n]{{0,80}}\?",
    "asks where to get it": r"\b(?:where (?:can|could|do|might) (?:I|we)|is there|are there|anyone (?:know|aware)|any(?:one|body) know)\b[^.!\n]{0,140}\b(?:database|list|dataset|data|solutions?|tools?|service|software|platform|CRM|app)\b[^.!\n]*\?",
    "titled as a request": rf"^Ask HN:[^\n]*\b(?:recommend\w*|alternatives?|looking for|simple CRM|solution)\b",
    "asks for quotes": r"\b(?:please\s+)?(?:DM|message|email|contact)\s+me\s+with\b[^.]{0,80}\b(?:price|pricing|quote|rates?|portfolio)",
}

BLOCKS = {
    "pitching": r"\b(?:look no further|you['’]ve found us|we['’]ve got you covered|has you covered|(?:sign|signing) up (?:free|today|now)|free trial|book a (?:call|demo)|try it (?:free|now)|check out (?:our|this|my)|explore now|get started|contact us|our (?:tool|product|platform|service)s? (?:is|can|helps?)|I built|so I (?:built|made)|we built|Show HN|I['’]d recommend \w+|could be a good fit|let me help|give (?:our|us)|sponsored|affiliate|you can join|just launched|now listed|our guide|read more|learn (?:more|how)|we compared|compared (?:for|side)|discover the best|we can help|is worth a look)\b",
    "addressed to buyers": r"\b(?:if|when|are|for|who|clients|anyone|someone|people|teams|businesses|founders)\s+(?:you(?:['’]re| are)?\s+|who(?:['’]s| are| is)?\s+|thinking of\s+|really\s+)?looking for\b(?<!we are looking for)(?<!I am looking for)|^\W*(?:searching|looking) for\b[^.?!\n]{0,90}\?|^\W*(?:need|looking for) [^.?!\n]{0,60}\?\s*\W*\s*(?:discover|check|get|try|choose|contact|we|our|explore|download)\b|\b(?:are )?you(?:['’]re| are)? looking for\b|\blooking for [^.?!\n]{0,60}that can help you\b",
    "hiring": r"\b(?:apply (?:here|now|by|at)|job description|remote (?:job|role)|#(?:jobs?|hiring|remotejobs|marketingjobs)|full[- ]time|salary|internships?|(?:CRM|software|marketing|sales|product)\s+(?:\w+\s+){0,2}(?:managers?|engineers?|developers?|analysts?|coordinators?|executives?|assistants?|officers?|architects?|experts?|specialists?|scientists?)|role at|we are hiring|ONSITE|\|\s*(?:remote|full[- ]time))\b",
    "job seeking": r"\b(?:willing to relocate|résumé|resume/cv|open to (?:remote|work|full)|years?['’]? (?:of )?experience|looking for (?:\w+ ){0,3}(?:work|jobs?|roles?|opportunities|contracts?))\b",
    "advice about finding buyers": r"\b(?:buyer intent|buying intent|high intent|buyer signal|signal(?:s| words| quoted)|exact phrases?|intent (?:signals?|phrases?)|score (?:fit|intent)|finding buyers|spotting buyers|watch for|leads? (?:from|on) (?:reddit|bluesky|x))\b|[\"“”][^\"“”]*\b(?:recommend|looking for|recommendations)\b[^\"“”]*[\"“”]",
    "past tense": r"\b(?:I|we|he|she|they|\w+)\s+(?:was|were)\s+(?:\w+\s+)?looking for\b|\bused to look\b|\b(?:so )?(?:excited to discover|glad I found)\b|\bfound (?:exactly|the exact)\b",
    "news about someone else": r"\b(?:investigation found|told reporters|according to|the contract went|[Tt]he agency is|contracting document|said the)\b",
    "adult": r"#(?:onlyfans|escort|nsfw|adult\w*|fansly|swagency)\b",
    "already found it": r"\blooking for (?:a |an )?[\w ]{0,20}(?:like this|exactly this)\b",
    "wants a name, not a purchase": r"\blooking for (?:a |the )?\w+ name\b",
    "not looking": r"\b(?:give up|keep|not|stop|stopped|instead of|never) (?:really |actively )?looking for\b",
}

DETAILS = {
    "volume or budget": r"(?:[$€£₹]\s?\d|\b\d[\d,.]*\s?(?:k|lakh|crore|seats?|users?|contacts?|people|reps?|employees|leads?)\b|\bbudget\b|\bpaid project\b)",
    "asks for price": r"\b(?:pricing|price per|quotes?|rates?|cost)\b",
    "must-haves": r"\b(?:must|need(?:s)? to|we need|should (?:be|have)|ideally|preferably|required|requirements?|self[- ]host\w*|integrat\w+|complian\w+|GDPR|DPDP|SOC ?2)\b",
    "deadline": r"\b(?:deadline|due|asap|urgent(?:ly)?|this (?:week|month|quarter)|by (?:end of|next))\b",
    "replacing something": r"\b(?:switch(?:ing)? from|replac(?:e|ing)|alternatives? to|moving (?:off|away)|migrat\w+)\b",
    "buying for a team": r"\b(?:our (?:team|company|startup|agency|clients?)|we(?:['’]re| are| need)|my (?:team|company|startup|clients?|business))\b",
}

_c = lambda table: {k: re.compile(v, I | re.M) for k, v in table.items()}
ASKS_RE, BLOCKS_RE, DETAILS_RE = _c(ASKS), _c(BLOCKS), _c(DETAILS)
# case-sensitive so "The agency is" (news style) stays distinct from shouting
BLOCKS_RE["news about someone else"] = re.compile(BLOCKS["news about someone else"], re.M)


@dataclass
class Verdict:
    buyer: bool
    asks: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    details: list = field(default_factory=list)


def judge(text):
    def hits(table):
        return [name for name, rx in table.items() if rx.search(text)]
    asks, blocks = hits(ASKS_RE), hits(BLOCKS_RE)
    return Verdict(bool(asks) and not blocks, asks, blocks, hits(DETAILS_RE))
