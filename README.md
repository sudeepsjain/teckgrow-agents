# TeckGrow agents

Agent packages for [TeckGrow Private AI](https://github.com/sudeepsjain/teckgrow-private-ai),
the tool that runs a small language model on your own Windows PC. The tool is the engine: model,
self-test, chat, routines, consent, masking. The agents live here, and you add only the ones you want.

| Package | Agents | Connectors | Version |
|---|---|---|---|
| **Personal finance (India)** `finance-india` | Portfolio; Cash flow and goals; Bills and subscriptions; Insurance; Tax (India) | Bank statement CSVs, CAS PDF (CAMS/KFintech), broker holdings CSV, Zerodha Kite (official MCP server, read-only), insurance policies CSV, assets you type in | 0.3.0 |

What each agent answers:

| Agent | Ask it | How it works |
|---|---|---|
| Portfolio | "What is my net worth?" "Is my portfolio too concentrated in IT?" | Holdings from every source, the newer one wins when two overlap |
| Cash flow and goals | "What did I spend on dining in October?" "Can I meet my home goal?" | Transactions sorted by fixed rules, then the small model |
| Bills and subscriptions | "What do I pay every month?" "Did any bill go up?" "What's due in the next two weeks?" | Regular payments found by plain rules: the same payee in two or more months, at most twice a month. Day-to-day spending is left out |
| Insurance | "Is my life cover enough?" "Which renewals are due next month?" "Did I pay my term premium?" | Your policies.csv, checked against bank payments; cover by common rules of thumb, which it names |
| Tax (India) | "How much of my 80C limit have I used?" "What are my unrealised capital gains?" | 80C and 80D evidence from statements and the CAS; gains by how they're taxed; the rules are dated and named in every answer |

Each package comes with made-up sample data, so you can try it before connecting anything of yours.

## Add an agent

1. Install TeckGrow Private AI and finish its setup (machine check, model install, self-test).
2. Open this repository's **Releases** page and download the package's `.zip`, for example
   `finance-india-0.3.0.zip`. Don't unzip it.
3. In TeckGrow Private AI, go to **Agents → Add an agent**, choose the zip, and select **Upload and review**.
4. Read what it shows before you install: each agent's data, each connector's internet access,
   and what may go to a large model. Then select **Install**.
5. Open the agent and choose **Try it with sample data**, or add your own sources.
6. Go to **Setup → Self-test** and run it again, so the new agent's own checks run on your machine.

Then ask in the chat. The orchestrator picks the right agent, or you can choose one.

From the command line: `tgagent add finance-india-0.3.0.zip`.

**Check the file.** The tool shows the zip's SHA-256 before you install. It should match the
`sha256` for that package in [`catalogue.json`](catalogue.json). In PowerShell:
`Get-FileHash finance-india-0.3.0.zip`. If it doesn't match, don't install it.

A package's code runs on your computer with your permissions. The tool gives each agent only the
record types it declares, and lets each MCP connector call only the tools it lists. Even so, add
packages only from a source you trust.

## Limits

- **Cash flow and goals** works in calendar months. It can't answer "last week" or a date range
  yet: it answers with the latest whole month. So ask about a month ("in November", "this
  month") and schedule routines monthly.
- **Bills** needs at least two months of statements to call a payment regular. Dates after your
  latest statement are expected from each payment's usual day, not seen.
- **Insurance** reads cover and premiums from policies.csv, which you keep up to date. Its cover
  checks are rules of thumb (life: 10 years of take-home pay plus loans; health: ₹10 lakh of family
  cover of your own), not advice.
- **Tax (India)** uses the rules in force from 23 July 2024 (Finance Act 2024), named in every
  answer; check later Budgets. 80C and 80D count only under the old regime. Purchase dates come
  from the CAS, so shares and ETFs are treated as held over a year, and the long-term figure may be
  too high. Gains already realised this year aren't known. A chartered accountant should confirm.
- The bank connector reads the two sample bank layouts. Real banks' formats need one module each.
- The Kite connector has been tested against a fake server only.
- Answers are information, not financial advice.

## Write your own

See [AUTHORING.md](AUTHORING.md). To publish:

```powershell
python build.py        # validates each package and writes dist\<id>-<version>.zip and catalogue.json
pytest                 # where the tool is installed (pip install -e ..\teckgrow-private-ai)
```

The zips build the same way every time, so the SHA-256 in `catalogue.json` can be checked by anyone
who builds from the same commit. Attach the zips from `dist\` to a GitHub release.

## Licence

MIT. See [LICENSE](LICENSE). The sample data is made up.
