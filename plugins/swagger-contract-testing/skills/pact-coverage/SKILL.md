---
name: pact-coverage
description: >
  Runs a coverage check to find which API operations, status codes, request body
  required fields, and response body required fields are NOT exercised by existing
  Pact consumer tests. Invoke this skill whenever the user asks "what's not covered
  by my pacts?", "which endpoints are missing pact tests?", "do my pact files cover
  the full spec?", "how complete is my pact coverage?", "which required fields
  aren't tested?", or any time they have Pact v2/v3/v4 JSON files and want to
  measure contract test coverage against an OpenAPI spec. Also supports AsyncAPI
  3.x specs with Pact message pacts (Kafka, SNS/SQS, RabbitMQ events): invoke when
  the user asks which channels, message variants or required payload fields are not
  covered by their message pacts. Also invoke when they
  say they want to improve pact coverage or find coverage gaps — even if they
  don't say "pact-coverage" explicitly. Do NOT
  invoke for running provider verification, publishing pacts to a broker, or
  checking can-i-deploy; use the pactflow skill for those.
argument-hint: "[./consumer-src path/to/openapi.yaml \"pacts/*.json\"]"
metadata:
  context: fork
  agent: general-purpose
---

# Pact Coverage

> **Two flows live in this file.**
> - **Consumer coverage artifact** (`scripts/consumer_coverage.py`): the consumer's code sets the denominator, a spec is
>   optional, and the script only ever writes an artifact that validates against the schema. Start at
>   [Consumer coverage artifact](#consumer-coverage-artifact-schema-100). The spec and pact selection steps in this file
>   (`AskUserQuestion` prompts, "you MUST follow one of these paths") do **not** apply to it.
> - **Spec-driven report** (`scripts/parse_pact_coverage.py`): the provider spec sets the denominator and the exit code is
>   0, 1 or 2. Everything from [OpenAPI spec selection](#openapi-spec-selection) to the end of the file belongs to it,
>   except the consumer section.

Analyses Pact v2/v3/v4 interactions against an OpenAPI spec and reports gaps across
four core dimensions: path/method, status codes, request body required fields, and
response body required fields. An optional fifth dimension — consumer code status
branch analysis — surfaces status codes the consumer handles in code but hasn't
tested in any pact. Never modifies files.

When the spec is an AsyncAPI 3.x document the same skill measures Pact **message** pacts instead; see [AsyncAPI mode](#asyncapi-mode).

**Prerequisites:** a code-intelligence tool is recommended but not required. Any knowledge-graph / repo-map tool works (ripwire, codebase-memory-mcp, repowise, graphify, Aider repo-map, …); ripwire is preferred when installed (see [ripwire MCP setup](#ripwire-mcp-setup) below, or [`references/install-ripwire.md`](references/install-ripwire.md)). Without any graph tool the agent falls back to `Grep`/`Glob`/`Read`, with lower route-discovery confidence. The CI scripts take routes explicitly via `--consumer-routes`, so they work with output from any tool.

---

## What this measures

Pact coverage answers one question: **do the consumer's pact files exercise everything the consumer actually uses from the provider?**

The provider's OAS describes its full surface — but the consumer only calls a subset of it. Measuring coverage against the full OAS produces false gaps (unused provider endpoints appearing as uncovered). The correct denominator is the *consumer-filtered provider OAS*: the slice of the provider's OAS that the consumer actually calls.

Flow:
1. **A code-intelligence tool (or plain search) scans the consumer codebase** → discovers which provider paths/methods the consumer calls
2. **The provider OAS is filtered** to only those routes (removing unused endpoints)
3. **Pact files are compared** against the filtered OAS → gaps = operations/codes/fields the consumer calls but hasn't exercised in any pact interaction

---

## Code-intelligence tool setup

The `swagger-contract-testing:pact-coverage` agent uses whichever code-graph MCP tools are connected for adaptive route discovery, preferring ripwire. Connect one before running coverage interactively for best results; register other tools per their own docs. Example for ripwire:

**Register in one command:**
```bash
ripwire wrap claude   # prints the command to run
# → claude mcp add ripwire -- ripwire --mcp
```

Or add to `mcp.json`:
```json
{ "mcpServers": { "ripwire": { "command": "ripwire", "args": ["--mcp"] } } }
```

For full install instructions → [`references/install-ripwire.md`](references/install-ripwire.md)

For CI usage (no agent, no MCP), see the Scripts section below.

---

## OpenAPI spec selection

> **NEVER synthesize or hallucinate an OAS. Only use a real spec from disk, a URL, PactFlow, or the `oas-generator` skill — which performs static analysis of real source code, not hallucination.**

Before running the coverage check, resolve which spec file to use:

**If `--spec` was not provided or is ambiguous**, search the project for OpenAPI/Swagger files:
```bash
find . -maxdepth 4 \( -name "openapi.yaml" -o -name "openapi.json" \
  -o -name "swagger.yaml" -o -name "swagger.json" \
  -o -name "asyncapi.yaml" -o -name "asyncapi.json" \
  -o -name "*asyncapi*.yaml" -o -name "*asyncapi*.json" \
  -o -name "*openapi*.yaml" -o -name "*openapi*.json" \
  -o -name "*swagger*.yaml" -o -name "*swagger*.json" \) \
  -not -path "*/node_modules/*" -not -path "*/.git/*"
```

After finding candidates, **validate each file is an actual OAS/Swagger document** — open it and
confirm it has an `openapi`, `swagger`, `asyncapi`, or `paths` top-level key. Discard files that don't (e.g.
MCP server descriptors, schema files, workflow configs). If discarding reduces the candidate list,
re-apply the rules below on the validated set.

Note: if no local spec exists because the consumer tests against an *external* provider (e.g. a
SaaS API), ask the user for the provider's OAS path or URL before proceeding.

### After validation — you MUST follow one of these three paths and no others:

- **No valid files found** — **STOP. Do not proceed. Do not generate or synthesize anything.** Use `AskUserQuestion` immediately:

```
AskUserQuestion({
  question: "No OpenAPI/Swagger spec found in this project. How would you like to provide one?",
  multiSelect: false,
  options: [
    { label: "I'll provide a file path", description: "Enter the local path to the spec" },
    { label: "I'll provide a URL", description: "Enter a URL to fetch the spec from" },
    { label: "Provider has a BDCT contract on PactFlow", description: "Fetch the provider OAS from PactFlow using contract-testing_get_bdct_provider_contract" },
    { label: "Generate from provider codebase", description: "Use the oas-generator skill (OpenAPI) or asyncapi-generator skill (event-driven services) to produce a spec from the provider's source code (requires ripwire)" },
  ]
})
```

  Then follow the path the user selects:

  - **Provide a file path / URL** — follow up with a free-text prompt for the specific path or URL. If the user cannot or does not provide one, stop with an error — do not proceed.
  - **Provider has a BDCT contract on PactFlow** — call `contract-testing_get_bdct_provider_contract` with the provider name and version to retrieve the OAS. Write the response body to a temp file and use that as `spec_path`.
  - **Generate from provider codebase** — **invoke the `swagger-contract-testing:oas-generator` skill** with the provider codebase path. Once the skill produces a spec file, use that path as `spec_path` and continue. Note: the generated spec may be incomplete for complex schemas but is always valid OAS and usable for path-coverage testing.

- **Exactly one valid file found** — use it automatically (no need to ask).

- **Multiple valid files found** — **STOP. Do not pick automatically.** You MUST use `AskUserQuestion` before proceeding:

```
AskUserQuestion({
  question: "Found multiple OpenAPI spec files. Which would you like to use?",
  multiSelect: false,
  options: [
    { label: "openapi.yaml", description: "./openapi.yaml" },
    { label: "docs/openapi.yaml", description: "./docs/openapi.yaml" },
    …one entry per file found…
    { label: "Specify my own", description: "I'll provide a custom path or URL" },
  ]
})
```

  If the user picks **Specify my own**, follow up with a free-text prompt for the path and use that.

---

## Pact file resolution

> **NEVER synthesize or generate pact JSON from scratch. Only use real pact files from disk, fetched from a broker, or produced by running the actual consumer test suite.**

**First, search for pact files on disk** in the standard locations:
```bash
find . -maxdepth 5 \( -path "*/pacts/*.json" -o -path "*/target/pacts/*.json" -o -path "*/build/pacts/*.json" \) \
  -not -path "*/node_modules/*" -not -path "*/.git/*"
```

**If pact files are found on disk**, proceed directly to the [Pact file selection](#pact-file-selection) step.

**If no pact files are found on disk**, **STOP. Do not proceed automatically.** You MUST use `AskUserQuestion` to ask the user how to obtain them:

```
AskUserQuestion({
  question: "No pact files found on disk. How would you like to obtain them?",
  multiSelect: false,
  options: [
    { label: "Fetch from PactFlow/broker (MCP)", description: "Use the connected PactFlow MCP tools to fetch the latest published pacts" },
    { label: "Provide broker URL + credentials", description: "I'll supply PACT_BROKER_BASE_URL and PACT_BROKER_TOKEN to fetch pacts via CLI" },
    { label: "Run consumer tests now", description: "Run the consumer test suite to generate fresh pact files" },
    { label: "Specify a path or glob", description: "I'll provide the path or glob pattern to the pact files" },
  ]
})
```

Then follow the path the user selects:

**Fetch from PactFlow/broker (MCP)**
Use `contract-testing_get_pacts_for_verification` or `contract-testing_list_pacticipant_versions`
to retrieve the latest published pacts for the consumer. Save each response body as
`pacts/{consumer}-{provider}.json`, then proceed with the coverage check.

**Provide broker URL + credentials**
Pass broker credentials — the script fetches pacts automatically:
```bash
uv run scripts/parse_pact_coverage.py --spec openapi.yaml \
  --consumer OrderClient \
  --broker-url $PACT_BROKER_BASE_URL \
  --broker-token $PACT_BROKER_TOKEN
```
Env vars `PACT_BROKER_BASE_URL`, `PACT_BROKER_TOKEN`, `PACT_CONSUMER` are read automatically if flags are omitted.

**Run consumer tests now**
1. Locate pact test files — search for `*pact*` / `*contract*` in test directories, or use
   a connected code-graph tool (e.g. ripwire: `ripwire . --for="pact consumer test setup"`).
2. Determine the exact run command from the project's build config (`package.json` scripts,
   `pyproject.toml`, `pom.xml` surefire, `build.gradle`, etc.).
   Examples: `npm run test:pact`, `pytest tests/pact/`, `mvn test -Dtest=*PactTest`.
3. Run the command. Generated pacts appear in `pacts/`, `target/pacts/`, or `build/pacts/`.

**Specify a path or glob**
Use the path or glob the user provides.

---

## Pact file selection

After resolving pact files (from disk, broker, or tests):

- If only **one** pact file is found, use it automatically (no need to ask).
- If **more than one** pact file is found, **STOP. Do not pick automatically.** You MUST use `AskUserQuestion` before proceeding:

```
AskUserQuestion({
  question: "Found N pact files. Which would you like to measure coverage for?",
  multiSelect: true,
  options: [
    { label: "consumer-A-provider.json", description: "…/pacts/consumer-A-provider.json" },
    { label: "consumer-B-provider.json", description: "…/pacts/consumer-B-provider.json" },
    …one entry per file…
    { label: "All of the above", description: "Run coverage across every pact file found" },
    { label: "Specify my own", description: "I'll provide a custom glob or file path" },
  ]
})
```

- If the user picks **All of the above**, pass every file to `--pacts`.
- If the user picks **Specify my own**, follow up with a free-text prompt for the glob or path, then use that.

---

## Consumer codebase path

Before invoking the agent, resolve the consumer codebase root (`consumer_root`).

If the user provided it as an argument (e.g. `./consumer-src`), use that directly.

Otherwise, **ask**:

```
AskUserQuestion({
  question: "Where is the consumer codebase? Provide the path to the source root.",
  multiSelect: false,
  options: [
    { label: "Current directory (.)", description: "Use the current working directory" },
    { label: "I'll specify a path", description: "Enter the path to the consumer source root" },
  ]
})
```

If the user picks **I'll specify a path**, follow up with a free-text prompt. Do not proceed without a valid `consumer_root`.

---

## Running coverage

Pass the three resolved inputs to the `swagger-contract-testing:pact-coverage` agent:
- `consumer_root` — path to the consumer codebase (resolved above)
- `spec_path` — path to the provider OAS (resolved in OpenAPI spec selection)
- `pact_glob` — glob or list of pact files (resolved in Pact file selection)

The agent will:
1. Use the available code-intelligence tools (ripwire preferred, else any code-graph tool, else Grep/Glob) to discover which provider routes the consumer calls
2. Build a consumer-filtered provider OAS
3. Run `parse_pact_coverage.py` and report the gaps

The agent **does not** prompt for missing inputs — it will hard-stop with an error if any of the three are absent. Ensure all three are resolved before invoking.

The agent handles all framework-specific patterns (direct HTTP clients, class-based wrappers, deserialization sites, string-dispatch) automatically.

---

## AsyncAPI mode

When `spec_path` is an AsyncAPI 3.x document, `parse_pact_coverage.py` switches to message-pact
coverage automatically. Pact files must contain message interactions (v3 `messages`, v4
`Asynchronous/Messages`). Run it directly; code-graph route discovery does not apply in this version, so
skip the agent's route-discovery steps and pass the channels the consumer subscribes to yourself:

```bash
uv run scripts/parse_pact_coverage.py \
  --spec asyncapi.yaml \
  --pacts "pacts/*.json" \
  --consumer-channels '["orders.created","orders.events"]'
```

Ask the user which channels the consumer uses if it is not obvious from the code; without
`--consumer-channels` every channel in the spec is measured and unused ones show as gaps.
By default only `send` operations are measured (what the provider publishes);
`--include-actions send,receive` widens that for specs written from the consumer's side.

| Section | Covered means |
|---------|---------------|
| 1 · CHANNEL / OPERATION | ≥1 pact message matches one of the operation's messages |
| 2 · MESSAGE VARIANTS | Each message (e.g. each `oneOf` variant) has ≥1 matching pact message |
| 3 · PAYLOAD REQUIRED FIELDS | Every `required[]` payload field appears in ≥1 matching pact message |
| 4 · HEADER REQUIRED FIELDS | Every `required[]` header field appears in ≥1 matching pact message's metadata (case-insensitive) |

Pact messages are matched by channel metadata (`topic`, `kafka_topic`, `queue`, `routingKey`,
`channel`), then by description equal to the message key/`messageId`/`name`/`title`, then by payload
shape. **Ambiguous** and **unmatched** pact messages are listed but do not change the exit code; fix
them by adding a `topic` (or equivalent) metadata entry to the pact message. Exit codes are as for
HTTP: `0` full coverage, `1` gaps, `2` error.

---

## Consumer coverage artifact (schema 1.0.0)

Publishes the shared coverage artifact (`participant.role: consumer`) using the **consumer model**: the
consumer's code sets the denominator, pacts say what is Tested, a provider spec (optional) only adds detail.
Levels: operations, responses (success + statuses the handling code checks), valid inputs, response fields the
code reads, input → response (interactions). Invalid inputs are not measured. The artifact carries evidence
(asserted / declared / waived) and totals counted by evidence; it has no states or percentages, and the script's
summary derives them as Tested / Not tested / Excluded. Unresolved calls and unmatched interactions are listed, never dropped; over-specified pact fields and pact
statuses the code does not handle are observations. Model, samples and schema:
[`references/coverage-artifact-1.0.0-README.md`](references/coverage-artifact-1.0.0-README.md).

**1. Discover (agent).** Write a manifest tied to the commit, one per consumer→provider pair, with repo-root-relative
paths: [`references/consumer-manifest.md`](references/consumer-manifest.md). Give every call a `callSite` with file, line and
symbol, and a `tests` entry for each pact interaction you can place. Check status codes in the code that handles each
call, not across the repo. Record what the code reads, not the spec's `required[]`.

- A code-intelligence tool that reports zero hits has not proved there are no calls. An unindexed project returns
  `complete` with no results (`ripwire --grep`, `--callers` through untyped objects). Cross-check one HTTP-client search
  with plain `grep`/`rg` before trusting a count of zero.
- Pair per provider, not per repo. A provider you cannot name from a pact or the broker gets the name the code or config
  implies, and the manifest says so in `notes`.
- Third-party SDKs and calls to hosts outside the pair are left out. Message pacts are not supported: the script reports
  them under `notMeasured`; use the AsyncAPI path below for message coverage.
- Check a provider name against `list_pacticipants` before guessing one (see the manifest reference).

**2. Get the pacts.** In order of preference:

1. Pact files on disk (`pacts/`, `target/pacts/`, `build/pacts/`, also `<module>/target/pacts/`). They can be stale: check `source.pacts` in the artifact. A pact file whose provider is this repo is not a consumer pair.
2. The broker, read-only: `--broker-url https://<tenant>.pactflow.io`. The token comes from `PACT_BROKER_TOKEN` (the
   `--broker-token` flag works but shows in the process list; never print it). The PactFlow MCP `get_pacts_for_verification`
   returns links only, never pact JSON, so it can find the consumer version but cannot supply the pact.
3. Run the repo's own consumer tests to write the pacts.
4. No pacts: `--no-pacts`. Every item is reported Not tested, which says nothing about whether tests exist.

**3. Spec (optional).** It adds declared statuses and nothing else. For a PactFlow BDCT provider, use
`contract-testing_get_latest_pacticipant_version` for the version number, then `get_bdct_provider_contract`; the OAS is
`_embedded.providerContract.content` (a YAML string). Do not use the consumer's own generated spec.

**4. Calculate** (plain script, deterministic). **The artifact is always schema-valid or it is not written:**

```bash
uv run <skill dir>/scripts/consumer_coverage.py --manifest consumer-manifest.json --pacts "pacts/*.json" \
  [--spec provider-openapi.yaml] [--locations full|hashed|none] [--exclude-statuses 418] \
  [--pairwise-cap 20] [--verifications verifications.json] [--strict] --out coverage-artifact.json
# no pacts on purpose:     --no-pacts           (instead of --pacts)
# pact from a broker:      --broker-url URL [--consumer C] [--provider P]
# broker first, no manifest yet: --fetch-only --broker-url URL --save-pacts DIR --consumer C --provider P
#   (saves the pact and prints the `tests` keys the manifest needs)
```

- Run it with absolute paths: relative ones resolve against the directory you run it from.
- **Schema gate.** Every artifact is validated against the pinned schema before it is written. If it does not validate, the
  script writes **nothing**, prints `consumer coverage INVALID, NO artifact written` with the failing paths, and exits **2**
  (with or without `--strict`). Read the errors, fix the manifest, and run the script again. Repeat until it exits 0 and
  prints `schema check: valid`. Never hand-edit the artifact, never publish one that did not come from a run that printed
  `schema check: valid`, and never keep a file from an earlier run after a run exits 2. (`--check` is still accepted; it
  does nothing now.)
- Any other failure (an unreadable manifest, for example) prints `consumer coverage skipped: ...` on stderr and exits 0, so a
  broken manifest can look like zero coverage; `--strict` exits 1 instead. Check that the run printed `schema check: valid`.
- It prints a self-check: locations, items without `derivedFrom`, and why a level is n/a. Its `warnings` list names
  unknown manifest keys, template syntax left in a path (`${id}`), call sites without a symbol, `tests` keys that
  match no interaction, interactions with no `tests` entry, and pacts built from another commit.
- `--pacts` files for another provider or consumer than the manifest names are skipped and reported.

Gap closing: where the code really varies inputs, `operations[].suggestions.coveringArray` lists the fewest new
interactions covering every uncovered pair (capped; `truncated` says when it was cut short, including when the
candidate pool was).
Where the code varies two or more inputs, `operations[].crossCoverage` also measures pairwise coverage of those inputs.
`--verifications` takes a JSON map of `<pact file>#<description>` (or just the description) to a provider verification
result URL; it is attached to the pact reference and never changes coverage.

---

## Spec-driven report: `parse_pact_coverage.py`

> Everything below this line applies to `scripts/parse_pact_coverage.py` only. The consumer artifact above always exits
> 0 and has no Sections 1-5.

## Interpreting the report

| Section | What it measures | Covered means |
|---------|-----------------|---------------|
| 1 · PATH / METHOD | Each OAS operation | ≥1 pact interaction matches method + path |
| 2 · STATUS CODES | Per covered operation | Every documented 2xx/4xx code has a pact response |
| 3 · REQ BODY FIELDS | Required request fields | Every `required[]` field appears in ≥1 pact req body |
| 4 · RESP BODY FIELDS | Required response fields per (op, code) | Every `required[]` field appears in ≥1 pact resp body |
| 5 · STATUS BRANCHES | Consumer code branches on status codes (optional) | Every status the consumer explicitly checks is tested in pact |

Default exclusions: 500, 501, 502, 503. 3xx, 5xx, wildcard codes, and `default` are
always silently skipped. Section 5 appears only when `--consumer-root` is passed.

**Schema quality warnings (⚠):** when an OAS operation has response/request body properties
but no `required: [...]` array, Sections 3 and 4 report N/A. The script emits a ⚠ warning
listing which fields the pact already sends that aren't measured, and suggests adding
`required:` to the OAS schema to unlock field-level coverage. These warnings do not affect
the exit code.

For dimension details, path matching, and limitations →
[`references/coverage-concepts.md`](references/coverage-concepts.md).

---

## Filling gaps

| Gap type | Recommended action |
|----------|--------------------|
| Entire operation not covered (Section 1) | Invoke the `pact-generator` agent |
| Missing status code (Section 2) | Add an interaction with that status; use the pactflow skill for provider state hints |
| Missing required request field (Section 3) | Enrich an existing interaction's request body |
| Missing required response field (Section 4) | Enrich an existing interaction's response body for that (op, status) |
| Status code handled in code but not in pact (Section 5) | Add a pact interaction for that status code, or verify the branch is covered via a provider state |
| ⚠ OAS has properties but no `required[]` (Sections 3/4 N/A) | Add `required:` to the OAS requestBody or response schema to enable field-level coverage |

After adding or modifying interactions, re-run to verify exit code 0.

---

## Scripts (CI / advanced)

For headless CI usage without the agent. Both scripts are in the `scripts/` directory inside the
pact-coverage skill and support `uv run` (self-installing dependencies).

```bash
# Step 1: discover consumer routes (Strategy 1 only — simple consumers)
uv run scripts/build_filtered_oas.py \
  --consumer-root ./consumer-src \
  --output consumer-routes.json

# Step 2: filter provider OAS + measure coverage (Sections 1-4)
uv run scripts/parse_pact_coverage.py \
  --spec provider-openapi.yaml \
  --pacts "pacts/*.json" \
  --consumer-routes "$(cat consumer-routes.json)"

# With Section 5 (consumer code status branch analysis)
uv run scripts/parse_pact_coverage.py \
  --spec provider-openapi.yaml \
  --pacts "pacts/*.json" \
  --consumer-routes "$(cat consumer-routes.json)" \
  --consumer-root ./consumer-src

# Fetch pacts from broker directly (no local files needed)
uv run scripts/parse_pact_coverage.py \
  --spec provider-openapi.yaml \
  --consumer OrderClient \
  --broker-url $PACT_BROKER_BASE_URL \
  --broker-token $PACT_BROKER_TOKEN
```

| Script | Purpose |
|--------|---------|
| `scripts/parse_pact_coverage.py` | Coverage checker (v2/v3/v4). Flags: `--spec`, `--pacts`, `--consumer-routes` (filtered OAS), `--consumer-root` (Section 5), `--exclude-codes`, `--json`, `--broker-url`/`--broker-token`/`--consumer` (broker fetch), `--consumer-channels` and `--include-actions` (AsyncAPI mode) |
| `scripts/build_filtered_oas.py` | CI tool: single-strategy route discovery (outputs `--consumer-routes` JSON for `parse_pact_coverage.py`). `--tool ripwire\|codebase-memory\|graphify\|repowise\|aider\|grep\|auto` (`repowise` runs `repowise ask`, which makes an LLM call; `codebase-memory` indexes in fast mode then regex-searches); for any other tool pass `--tool-cmd '<command>'` (`{root}`, `{query}` substituted). Non-ripwire output is free text, so routes are extracted heuristically — review them |

`async_coverage.py` is imported by `parse_pact_coverage.py` and is not run directly.

**Exit codes for `parse_pact_coverage.py`:** `0` = full coverage across all 4 dimensions · `1` = gaps found · `2` = error (spec/pact unparseable, consumer-filtering failed). Section 5 gaps do **not** affect the exit code.

**Note:** `build_filtered_oas.py` runs one discovery pass only; non-ripwire tools give lower-confidence routes. For consumers with class-based HTTP clients or unusual patterns, use the interactive agent which tries all strategies.
