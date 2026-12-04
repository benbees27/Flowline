# Flowline

A local workflow automation app in the style of [n8n](https://n8n.io) and Activepieces: build automations by placing steps on a canvas and wiring them together. A trigger starts the workflow, each step passes **items** (plain JSON objects) to the next, and every run is recorded so you can see exactly what flowed through each connection.

```
python flowline.py                          # editor at http://127.0.0.1:8705
python flowline.py --run hacker-news-digest # run one workflow from the command line (for Task Scheduler)
python flowline.py --selfcheck
```

## Steps

| Group | Step | What it does |
|---|---|---|
| Triggers | Manual trigger, Schedule, Webhook | Start on Run, every N minutes while the workflow is switched on, or when something POSTs to `http://127.0.0.1:8705/hook/<path>` |
| Web | HTTP request, Read RSS feed | Call any API (GET to DELETE, headers, body) or turn a feed into items |
| AI | Ask a local model | Prompt a model in Ollama once per item, with an optional JSON answer |
| Data | Set fields, Split list, Limit, Sort, Remove duplicates, Combine items, Extract with regex | Reshape items; "Remove duplicates" can remember keys between runs, which gives you "new posts only" |
| Logic | If, Wait | Send items down a true or false path, or pause between calls |
| Files | Write file, Read file | Markdown, text, JSON, JSON Lines or CSV, with optional appending |

Settings can use templates: `{{ title }}`, `{{ response.body.0.name }}` and `{{ $today }}`, with filters like `{{ summary | strip_html | truncate:200 }}`. The filters are `upper`, `lower`, `trim`, `json`, `length`, `truncate`, `default`, `strip_html`, `first`, `join` and `number`. A setting that is just one template keeps the value's type, so lists stay lists.

## The editor

- **Canvas:** double-click (or <kbd>Tab</kbd>) to add a step, drag from a step's right-hand dot to connect it, and drop on empty space to add a connected step. Scroll to zoom, drag the background to pan, <kbd>F</kbd> to fit, <kbd>Del</kbd> to remove. Connections that would form a loop are refused.
- **Running:** <kbd>Ctrl</kbd>+<kbd>Enter</kbd> runs the workflow. Steps light up as they finish, and each connection shows how many items went through.
- **Inspector:** select a step to edit its settings and see its output as a table or JSON. Click a field name from the previous step to insert it as `{{ name }}`.
- **Runs:** with no step selected, the panel lists the last 30 runs. Click one to replay its counts on the canvas.
- **Saving:** everything saves automatically. Workflows are JSON files in `workflows/`.

## Examples it ships with

- **Hacker News digest:** RSS front page → top 6 → qwen writes a one-line summary of each → `output/hn-digest-<date>.md`. A test run took 28 seconds.
- **New Ollama releases:** hourly GitHub API call → split the releases → only ones not seen before → `output/ollama-releases.jsonl`.
- **Webhook inbox:** POST a message to `/hook/inbox`; high-priority messages are timestamped into `urgent.jsonl` and the rest go to `inbox.jsonl`. Accepts JSON or form posts.

## Safety

The server listens on 127.0.0.1 only and rejects requests addressed to other host names. Editing requests must be JSON, so other websites can't change your workflows. Written files are confined to `output/`, and a path like `../../x` is refused. A step that fails stops the run with its error shown on the step. Webhook paths accept any POST by design, so only switch on the workflows you mean to expose.

Uses only the Python standard library, plus Ollama for the AI step.
