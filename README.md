# dibs

**Someone just asked for what you sell. Call dibs.**

![The dibs app: people grouped by how ready they are, and one of them with what they wrote and why they fit](docs/app.png)

dibs finds public posts where people ask for a product like yours, throws out the vendor pitches and job ads, and shows you who is left, what they want and why they are worth a reply. It runs on your own computer. *(The posts in the picture are made up.)*

## Try it

Needs Python 3.10 or newer, and git.

```
pip install git+https://github.com/himanshu-zintlr/dibs
dibs ui --demo     # look around with made-up leads
dibs ui            # the real thing
```

That opens the app in your browser. It is free: no API key, no account, no cost. Prefer the terminal? Every command below works there too, and `dibs demo` shows a sample.

### Optional: AI

With your own key, AI checks each post, drafts replies for you to edit, and builds a signal pack from one sentence about what you sell.

- **Gemini:** has a free plan with a daily limit. Get a key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey), then pick Gemini in Settings and paste it. Or set `GEMINI_API_KEY`. On the free plan, Google may use what you send to improve its products.
- **DeepSeek:** paid. Pick it in Settings and paste your key, or set `DEEPSEEK_API_KEY`.
- **Claude:** paid. Install the extra, sign in, then pick Claude in Settings:

```
pip install "dibs-radar[ai] @ git+https://github.com/himanshu-zintlr/dibs"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

In the terminal, add `--ai gemini`, `--ai deepseek` or `--ai claude` to `dibs hunt` and `dibs add`.

## Type a company, get its buyers

```
dibs find example.com
```

Or type it on the Find page in the app. dibs reads what the company sells, writes the searches, and keeps digging until it has about 100 people: the last month first, then further down the results, then back to a year ago. Quiet markets end with fewer, because it does not pad the list. This needs an AI key (Gemini's free plan is enough).

Everyone it keeps lands in a group:

| Group | Meaning |
|---|---|
| **Asking now** | They want something like this today |
| **Has the problem** | They describe the problem you solve, but have not asked for a product |
| **Worth a look** | They do the kind of work you help with |
| **Asked earlier** | They asked more than a month ago and may have chosen by now (app only) |
| **Probably not** | A second AI look thinks they are a seller, a guide or after something else. Nobody is deleted: press Keep if it got one wrong (app only) |

To cover LinkedIn, Reddit, Quora, X and Facebook groups, add a Google search key in Settings or set `SERPER_API_KEY`. [Serper](https://serper.dev) gives 2,500 free searches with no card, and one full hunt uses up to 180. dibs reads the search results only and never opens those sites, so each lead starts as a short preview: open the post before you reply. With the key you can type a name instead of a website. Without it, dibs searches Hacker News, Bluesky and Stack Exchange, which is a trickle.

## New people every day

Press **Refresh** on any company, or switch on **Every day**. dibs then checks once a day while it is open, or as soon as you next open it. In the terminal, or from cron or Task Scheduler:

```
dibs refresh --pack crm
```

A refresh uses up to 30 Google searches, not 180, and spends them like this:

1. **The library, free.** dibs keeps every post it has seen, so what one company's hunt found can help another.
2. **Open sites, free.** Hacker News, Bluesky and Stack Exchange.
3. **New ideas.** AI reads how your real leads talk and writes up to 6 new searches. One that finds nobody in three tries is dropped.
4. **The searches that work.** Each search has a track record. The best run most often, and the rest take turns. Each looks back far enough to cover the time since its last turn.

With the AI off, the daily check skips Google, because most unread Google results are wrong. People found while it was off are checked at the next refresh once it is on.

Want more than what is new? **Dig deeper** goes further back for about 50 more people.

## Use it from your own tools

While `dibs ui` is running, it has a small API that only this computer can reach:

| Address | What you get |
|---|---|
| `GET /api/v1/leads?pack=crm&stage=asking&since=2026-12-01` | Your leads |
| `GET /api/v1/posts?q=apollo+india&limit=50` | Every post dibs has seen that has all these words |
| `GET /api/v1/searches?pack=crm` | Each search and how many people it found |
| `GET /api/v1/status` | What it is doing, the last refresh of each company, and searches left |
| `POST /api/v1/refresh` with `{"pack": "crm"}` | Starts a refresh. Send the header `X-Dibs: 1` |

```
curl http://127.0.0.1:4747/api/v1/leads?pack=crm
```

## Two more ways

**Hunt** does one quick pass for a ready-made or saved pack. It works without any key.

```
dibs hunt --pack agency-services --days 14
dibs hunt --pack crm --every 60        # keep sweeping
```

**Patrol** opens LinkedIn, Reddit or HubSpot searches in your own browser, for posts dibs missed. Paste one in to add it.

```
dibs patrol --pack b2b-data-india --site linkedin
dibs add --pack b2b-data-india --url https://... --hours-ago 3
```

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
| `nouns`, `rivals` | What buyers call it, and what they want to replace. dibs builds Google searches from these (optional) |
| `google` | Extra Google searches (optional) |
| `country` | Two-letter country for Google results (optional) |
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
| Gemini check (`--ai gemini`) | 40 of 45 (89%) | 40 of 51 |
| Free rules (default) | 32 of 52 (62%) | 32 of 51 |

Please read that with care. The posts were labelled by an AI (Claude), not by people, and judged by a smaller Claude model. The shipped version asks that model for a few extra fields, which was not part of the test. LinkedIn posts were not in the test at all, neither were Google results or these groups, and DeepSeek has not been measured yet. Details: [`eval/RESULTS.md`](eval/RESULTS.md).

**The second look** was measured on real Google results for a B2B data product, labelled by an AI from the previews. It set aside 20 of 37 wrong leads that the first check had let through, and 2 of 37 good ones. Its wording was tuned on those same leads, so expect a little less.

**Free rules on Google results** did badly: of 63 kept posts with a clear answer, 48 were wrong. Use AI for those.

## Build your own

[`BUILD_PROMPT.md`](BUILD_PROMPT.md) is one prompt that asks a coding agent to build a tool like this from nothing, with what we learned along the way.

## Privacy

- Leads, and every public post dibs has seen, are stored in `~/.dibs/dibs.db` on your computer. Set `DIBS_HOME` to move it.
- With AI on, the text of posts that pass the first filter, and what you say you sell, go to the provider you picked (Google, DeepSeek or Anthropic) under your own account.
- With a search key, the searches go to Serper, and a company's home page is opened once when you type its website.
- Keys saved in the app sit in a plain file, `~/.dibs/config.json`. Each is only sent to its own provider.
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
