# TeckGrow agents

Agent packages for [TeckGrow Local Agents](https://github.com/sudeepsjain/teckgrow-local-agents),
the tool that runs a small language model on your own Windows PC. The tool is the engine: model,
self-test, chat, routines, consent, masking. The agents live here, and you add only the ones you want.

| Package | Agents | Connectors | Version |
|---|---|---|---|
| **Personal finance (India)** `finance-india` | Portfolio; Cash flow and goals | Bank statement CSVs, CAS PDF (CAMS/KFintech), broker holdings CSV, Zerodha Kite (official MCP server, read-only), assets you type in | 0.2.0 |
| **Movie notes** `movie-notes` | Movie notes | Film diary and watchlist CSVs | 0.2.0 |

Each package comes with made-up sample data, so you can try it before connecting anything of yours.

## Add an agent

1. Install TeckGrow Local Agents and finish its setup (machine check, model install, self-test).
2. Open this repository's **Releases** page and download the package's `.zip`, for example
   `finance-india-0.2.0.zip`. Don't unzip it.
3. In TeckGrow Agents, go to **Agents → Add an agent**, choose the zip, and select **Upload and review**.
4. Read what it shows before you install: each agent's data, each connector's internet access,
   and what may go to a large model. Then select **Install**.
5. Open the agent and choose **Try it with sample data**, or add your own sources.
6. Go to **Setup → Self-test** and run it again, so the new agent's own checks run on your machine.

Then ask in the chat. The orchestrator picks the right agent, or you can choose one.

From the command line: `tgagent add finance-india-0.2.0.zip`.

**Check the file.** The tool shows the zip's SHA-256 before you install. It should match the
`sha256` for that package in [`catalogue.json`](catalogue.json). In PowerShell:
`Get-FileHash finance-india-0.2.0.zip`. If it doesn't match, don't install it.

A package's code runs on your computer with your permissions. The tool gives each agent only the
record types it declares, and lets each MCP connector call only the tools it lists. Even so, add
packages only from a source you trust.

## Limits

- **Cash flow and goals** works in calendar months. It can't answer "last week" or a date range
  yet: it answers with the latest whole month. So ask about a month ("in November", "this
  month") and schedule routines monthly.
- The bank connector reads the two sample bank layouts. Real banks' formats need one module each.
- The Kite connector has been tested against a fake server only.
- Answers are information, not financial advice.

## Write your own

See [AUTHORING.md](AUTHORING.md). To publish:

```powershell
python build.py        # validates each package and writes dist\<id>-<version>.zip and catalogue.json
pytest                 # where the tool is installed (pip install -e ..\teckgrow-local-agents)
```

The zips build the same way every time, so the SHA-256 in `catalogue.json` can be checked by anyone
who builds from the same commit. Attach the zips from `dist\` to a GitHub release.

## Licence

MIT. See [LICENSE](LICENSE). The sample data is made up.
