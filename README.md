# Is this change safe to ship?

This project asks one question about real code: **is this change safe to ship, and what proves it?** It is a learning project, so the aim is a system whose every part can be explained and defended.

**Status:** the first step is a small experiment to find out whether the idea works. Its refund service is built, and the checking is not: [docs/plan/REVISED.md](docs/plan/REVISED.md).

## The idea

| Idea | Meaning |
|---|---|
| **Promise** | One thing the software must do, in plain words, approved by a person |
| **Proof** | A real test run on the exact version of the code being checked |
| **Verdict** | `READY`, `NOT READY` or `CAN'T TELL`. Fixed rules decide it, never AI |

## What is here

| Path | What is there |
|---|---|
| [docs/plan/REVISED.md](docs/plan/REVISED.md) | The plan, its decisions and its issues |
| [experiment/](experiment/PROMISES.md) | The refund service, its five promises and its tests |
| [docs/adr/](docs/adr/README.md) | The decisions so far, and which still apply |
| [src/delivery_assurance/llm/](src/delivery_assurance/llm/) | The model adapter. It logs the tokens, time and cost of every call |
| [plugins/learning-project/](plugins/learning-project/) | The skills used to write the lessons |

## Setup

You need `git`, [uv](https://docs.astral.sh/uv/) and Docker. Run everything from the repository's root.

```bash
cp .env.example .env                # settings; if port 5432 is taken, see the notes in it
uv sync                             # Python packages
docker compose up -d --wait         # Postgres, which holds the log of model calls
uv run pytest                       # free, and makes no model calls
```

## The original capstone

This branch, `revised`, started from a finished app that checked supplied delivery records. That app, its lessons and its results are on [`main`](https://github.com/stevegreco/ai-delivery-capstone/tree/main), also tagged `capstone-original`. The tag [`capstone-one-app`](https://github.com/stevegreco/ai-delivery-capstone/tree/capstone-one-app) holds its last version, just before this work. Issue numbers starting with `W` in the code and the decision records refer to that project.
