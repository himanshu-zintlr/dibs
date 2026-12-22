"""All examples here are written for the tests; none is a real person's post."""
import pytest

from dibs import intent, packs

BUYERS = [
    "Looking for a B2B data vendor in India.\n\nWe need verified work emails of HR and finance contacts.\n- Around 1 lakh contacts\n- Bounce under 2%\n- Follows DPDP rules\n\nPlease DM me with:\n1. Price per verified email, with GST\n2. Where the data comes from\n\nIf you've used a good vendor, tag them in the comments.",
    "Can anyone recommend a CRM for a 12 person sales team? Moving away from HubSpot.",
    "We're looking for an agency to run our Google Ads. Budget $5k a month.",
    "Any alternatives to ZoomInfo that work in India?",
]
NOT_BUYERS = [
    "Looking for a B2B data vendor in India? We've got you covered. Verified emails, free trial.",
    "If you're looking for a CRM, check out our platform.",
    "Acme is looking for a CRM Manager to lead retention. Apply here.",
    'Search for "can anyone recommend a CRM" to find buyer intent on Reddit.',
    "I was looking for a CRM so I built one.",
    "I'm looking for software engineer roles, 5 years experience.",
    "ZoomInfo or Lusha? Our guide compares both.",
]


@pytest.mark.parametrize("text", BUYERS)
def test_buyers(text):
    assert intent.judge(text).buyer, intent.judge(text)


@pytest.mark.parametrize("text", NOT_BUYERS)
def test_not_buyers(text):
    assert not intent.judge(text).buyer, intent.judge(text)


def test_pack_fit():
    pack = packs.load("packs/b2b-data-india.json")
    assert packs.fit(pack, BUYERS[0])
    assert not packs.fit(pack, "Looking for a crypto market data provider")
    assert not packs.fit(pack, BUYERS[2])
