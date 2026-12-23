# dibs

**Someone just asked for what you sell. Call dibs.**

![The dibs app: scored leads on the left, one lead with its score explained on the right](docs/app.png)

dibs finds public posts where people ask for a product like yours, throws out the vendor pitches and job ads, and shows you what is left with a score and the reasons behind it. It runs on your own computer. *(The posts in the picture are made up.)*

## Try it

Needs Python 3.10 or newer, and git.

```
pip install git+https://github.com/himanshu-zintlr/dibs
dibs ui --demo     # look around with made-up leads
dibs ui            # the real thing
```

That opens the app in your browser. It is free: no API key, no account, no cost. Prefer the terminal? Every command below works there too, and `dibs demo` shows a sample.

### Optional: AI

With your own key, AI checks each post, drafts replies for you to edit, and builds a signal pack from one sentence about what you sell. You pay the provider for what you use.

- **DeepSeek:** open Settings in the app, pick DeepSeek and paste your key. Or set `DEEPSEEK_API_KEY`.
- **Claude:** install the extra, sign in, then pick Claude in Settings:

```
pip install "dibs-radar[ai] @ git+https://github.com/himanshu-zintlr/dibs"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

In the terminal, add `--ai deepseek` or `--ai claude` to `dibs hunt` and `dibs add`.

## Two ways to find buyers

**Hunt** searches sites that offer open APIs: Hacker News, Bluesky and Stack Exchange. Expect a trickle, not a flood: in our 30-day trial run, most packs found one lead or none.

```
dibs hunt --pack agency-services --days 14
dibs hunt --pack crm --every 60        # keep sweeping
```

**Patrol** is for sites that do not allow bots, such as LinkedIn. It opens searches in your own browser. You read them, copy a real ask, and paste it in to be scored. Without `--ai`, dibs trusts your pick and always saves it.

```
dibs patrol --pack b2b-data-india --site linkedin     # or reddit, hubspot
dibs add --pack b2b-data-india --url https://... --hours-ago 3
```

dibs never logs in to those sites, reads their pages or clicks anything on them.

## Then what

| Command | What it does |
|---|---|
| `dibs list` | Open leads, best first |
| `dibs claim 4` | Call dibs on lead 4 |
| `dibs drop 4` | Not for you |
| `dibs stats` | Your fastest dibs, average speed and weekly streak |
| `dibs graveyard` | Leads nobody claimed within 3 days |

Set `DIBS_SLACK_WEBHOOK` to a Slack incoming webhook to get new leads in a channel. dibs never comments, messages or posts to anyone it finds. Check each community's rules before you reply; some ban soliciting.

## Signal packs

A pack is a small JSON file that says what you sell and how buyers ask for it. Make one in the app under Packs, or copy one from [`packs/`](packs), edit it, and use it:

```
dibs hunt --pack ./my-pack.json
```

| Field | Meaning |
|---|---|
| `name`, `sells` | What the pack is |
| `queries` | Searches for Hunt |
| `patrol` | Searches for Patrol (optional) |
| `need` | A hunted post must mention one of these |
| `boost` | Words that make a lead a better fit (optional) |
| `exclude` | Words that mean it is about something else (optional) |
| `facts` | What AI may claim in a drafted reply (optional) |

New packs are the easiest way to contribute.

## How accurate is it?

We tested on 260 posts from all years that the filter had not been tuned on, about CRMs and business data.

| | Alerts that were real work buyers | Work buyers found |
|---|---|---|
| Claude check (`--ai claude`) | 40 of 47 (85%) | 40 of 51 |
| Free rules (default) | 32 of 52 (62%) | 32 of 51 |

Please read that with care. The posts were labelled by an AI (Claude), not by people, and judged by a smaller Claude model. The shipped version asks that model for a few extra fields, which was not part of the test. LinkedIn posts were not in the test at all, and DeepSeek has not been measured yet. Details: [`eval/RESULTS.md`](eval/RESULTS.md).

## Privacy

- Leads are stored in `~/.dibs/dibs.db` on your computer. Set `DIBS_HOME` to move it.
- With AI on, the text of posts that pass the first filter, and what you say you sell, go to the provider you picked (DeepSeek or Anthropic) under your own account.
- A DeepSeek key saved in the app sits in a plain file, `~/.dibs/config.json`. It is only sent to DeepSeek.
- The app only answers to your own computer, and other websites cannot talk to it.
- With Slack on, lead summaries go to your webhook.
- Nothing else is sent anywhere, apart from the searches themselves.

## Develop

```
git clone https://github.com/himanshu-zintlr/dibs
cd dibs
pip install -e ".[ai,dev]"
pytest
```

To add a site, write one `search(query, since_ts, limit)` function in `src/dibs/sources/`. Only sites whose terms allow automated access are accepted.

MIT licence.
