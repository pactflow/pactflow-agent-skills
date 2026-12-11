# Consumer discovery manifest (1.0.0)

Discovery (the agent, using ripwire / codebase-memory / graphify / plain search) writes this file for one
commit and **one consumer→provider pair**. `scripts/consumer_coverage.py` calculates coverage from it with no further
code analysis, so the same commit always gives the same artifact. **Never put code snippets or function bodies in it.**
Paths are relative to the repository root. If the working tree is dirty, say so in `notes`: the manifest is tied to the
commit, not to uncommitted edits.

```json
{
  "manifestVersion": "1.0.0",
  "tool": "ripwire",
  "commit": "9f2c1ab",
  "consumer": { "name": "checkout-web", "repository": "github.com/example/checkout-web" },
  "provider": { "name": "product-api" },
  "calls": [
    {
      "method": "GET",
      "path": "/products/{id}",
      "callSite": { "file": "src/api/products.ts", "line": 14, "symbol": "getProduct", "hash": "c0ffee01a1b2c3d4" },
      "successStatus": "200",
      "handledStatuses": ["404"],
      "handlers": [{ "file": "src/api/products.ts", "line": 21, "symbol": "getProduct" }],
      "nearestTest": { "file": "tests/products.pact.test.ts", "line": 10, "symbol": "get product" },
      "inputs": {
        "parameters": [
          { "name": "id", "in": "path" },
          { "name": "category", "in": "query", "values": ["books", "games"], "optional": true }
        ],
        "headers": [{ "name": "x-api-key" }],
        "body": [{ "name": "quantity" }]
      },
      "responseFields": { "200": ["id", "price.amount", "roles[].name"], "404": ["message"] }
    },
    { "unresolvedReason": "URL built from a runtime string", "callSite": { "file": "src/x.ts", "line": 5, "symbol": "load" } }
  ],
  "tests": { "<pact interaction description>": { "file": "tests/x.test.ts", "line": 30, "symbol": "it title" } }
}
```

## Scope: the code sets the denominator

List **every** HTTP call the code makes to the provider, not only the ones a pact covers. Operations is "operations the code calls
that a pact asserts": a manifest of only the pact's operations reports 100% and says nothing. For a large client (dozens of
methods) enumerate them all with `callSite`; reads and inputs may stay unrecorded for the ones you did not trace (say which in
`notes`). The script prints a hint when every listed operation has a pact: check it against the code.
Extracting call sites with a throwaway script or regex is fine for a big client; write `tool: "manual"` (or the tool's name) and
cross-check the count with a plain `grep`. Several client classes on the same configured host are one pair.

## Rules for discovery

| Field | Rule |
|-------|------|
| `path` | The path template built in the code (`/products/{id}`), not a concrete URL. Parameter names need not match the spec or the pact: `{id}` matches `{productId}` and `/products/7`. Move a query string into `inputs.parameters`. Never leave template syntax (`${id}`, `{{id}}`) in a path: the script warns and matches it literally. |
| `callSite` | **Always** `file`, `line` and `symbol`; `line` is the line of the HTTP request call, `symbol` the qualified method (`TenantService.lookup`). Point at the endpoint-specific method (`getUserDetails`), not the shared helper that sends the request (`gitHubGet`); list the helper under `handlers`. `hash` is optional (a hash of the call, never its source); when absent it is computed from kind, file, line and symbol. |
| `successStatus` | Omit if the code does not pin one. Pin it only when the code checks for that code; a status that only the pact or a test shows is not pinned. Then any 2xx counts as the success response: with a spec, the documented 2xx that an interaction returns (else the lowest), without one `2XX`. Pin it when the code accepts one specific code. |
| `handledStatuses` | Only statuses checked **in the code that handles this call** (the handler or wrapper), never repo-wide or in global middleware. `4XX` means the code treats any client error alike: it is Tested by any 4xx interaction. `non-2XX` (or `error`) means any non-success is one error branch: Tested by any non-2xx interaction. A specific code the code names is Tested by that status. 5xx, 3xx, other ranges and `default` are reported as Excluded. A generic wrapper that throws on any non-2xx and never names a code is `non-2XX`; if there is no check at all, leave the list empty. |
| `defaults` | Optional manifest-level object with `handledStatuses` and/or `handlers`, applied to every call that does not set its own. Use it for one shared wrapper (`HttpClient.fetch` that throws on any non-2xx) instead of repeating it on every call. |
| `handlers` | Locations of the code that checks the statuses or reads the fields, listed against non-success responses and response fields. When a wrapper checks the status and a controller maps it, list both. A handler's `line` is the line of the status check, the catch or the first read, whichever the handler is for. A shared handler used by several operations is one location. |
| `nearestTest` | One location of the closest existing test for the call. Not required when `tests` places the interactions. |
| `inputs.parameters` | `name`, `in` (`query`, `header`, `cookie`; `path` is accepted but not counted, because a path parameter is part of the operation's identity), optional `values` and `optional`. List `values` only where the code genuinely varies the input, taken from its types (enums, unions; a boolean is a two-value union, written `"true"`/`"false"`). Omit `values` for free-form inputs. More than 5 values are cut (large-enum limit). `optional: true` means the code sometimes leaves it out and drives the present/absent pairwise axis. |
| `inputs.headers` | The same as a parameter with `in: header`. List a header only where the code varies it or sets it conditionally (`optional: true`). A constant auth header (`x-api-key` on every call) and transport headers (`Host`, `Content-Length`) are left out. |
| `inputs.body` | Top-level and nested field names the code sends (`quantity`, `address.city`), with optional `values`/`optional`. Form-urlencoded bodies are parsed from the pact, so list the form fields by name. A body forwarded whole from the caller has no named fields: list none. |
| `responseFields` | Fields the code reads. Keys are a status, or `2XX`/`success` for the success response (they resolve to the same status as the success item, so `200` and `2XX` on two call sites merge). Dotted names descend into objects; a name through an array writes `roles[].name` (or plain `roles.name`: the script takes the first element). A `oneOf` variant's fields are listed only once the code reaches that variant. A runtime validator's required fields (zod, valibot, pydantic) are reads only if you decide they are; say which in `notes`. Fields read inside a helper (`page.number` read by `paginate()`) are reads too. |
| `readsNothing` | `true` when the code awaits the call and discards the body. The success status gets an empty read set, so every pact field is reported as over-specified. Without it, omitted `responseFields` mean "reads not recorded": no observations, and Response fields shows n/a. |
| `passThrough` | `true` (or a list of statuses) when the body is returned to the caller unread. No observations for those statuses: the code may well use any field downstream. |
| `unresolvedReason` | Set when the target operation cannot be worked out (a URL built from a runtime string, a URL handed back by the server such as a polling `status_url`). The call is listed as unresolved, never dropped. It may also carry `method`/`path`: leave `path` out when you have no real one (never a placeholder like `/`). When the spec or a pact shows the template (`/api/ai/status/{session_id}`), you may instead write the call with that template and say so in `notes`. |
| `tests` | Pact interaction → test location, so each item names the test that covers it. Keys, most specific first: `<pact file>#<description>`, `<description>#<providerState>`, `<description>`. Use the first two when descriptions repeat (a 200 and a 404 with the same description). A description with an interpolated value must match the pact's resolved text exactly. Use the test's `it()` title, or the `uponReceiving` line, as `symbol`, and say which in `notes`. An interaction with no entry gets no test location (a warning lists them). |
| `notes` | Free text for the next reader: assumptions, guessed provider names, what was left out. Never code. Not published. |

## Choosing `handledStatuses`

Ask one question: what does the code do with a non-success response from this call? Then pick the row.

| What the code does | `handledStatuses` |
|--------------------|-------------------|
| Names a code (`if (res.status === 404)`, `case 409`) | That code: `["404"]`. Each named code is a separate entry |
| Names a code and also treats every other failure alike | The code plus `non-2XX`: `["404", "non-2XX"]` |
| Checks success only (`!== 200`, `!res.ok`, `.success?`) and treats everything else as one error | `["non-2XX"]` |
| Treats any client error alike (`status >= 400 && < 500`, `HttpError4xx`) | `["4XX"]` (5xx stays Excluded) |
| A shared wrapper throws on any non-2xx and the call site or its caller handles the failure | `["non-2XX"]`, or set it once under `defaults` |
| The caller catches every error generically (`respond.error`, a bare `catch`) around a throwing wrapper | `["non-2XX"]` |
| A call that accepts any status on purpose (`check_status=False`) and reads the body only on success | Name the statuses it branches on (`["404"]`); add `non-2XX` only if it treats all other failures alike; empty if it never looks |
| A catch that only logs and rethrows, with no wrapper check and no status named | `[]` |
| A bare `catch` that rethrows a new error, with no wrapper check and no status named | `[]` (this is the row above: nothing names or handles a status) |
| A library rejects non-2xx by default (axios `validateStatus`, `raise_for_status`) and nothing in this repo catches or names a status | `[]`: the code does not handle a status. If a caller does catch every error generically, use `non-2XX` (the row above); the two rows differ only by whether something in the repo handles the failure |
| A named 5xx check (`status >= 500`) | `["non-2XX"]` and say so in `notes` (`5XX` is not supported) |
| Several success codes (200 result, 202 poll, 204 no body) | Pin `successStatus` to the main result (the code you check for, usually `200`) and list the other success codes by number in `handledStatuses` (`["202"]`); a 204 with no body also gets `readsNothing`. A call that returns 202 and checks no status at all: leave `successStatus` out and list nothing in `handledStatuses`. Never leave `successStatus` out while listing a 2xx code in `handledStatuses`: one interaction would count for both items (the script warns) |
| A 200 whose body carries an error (`error=` in a 200) | Not expressible: say so in `notes` |
| Statuses named by a shared error component or page that wraps the call (a `404`/`401` check in a server-await tag), not by the call's own wrapper or handler | Leave them out: they are not this call's handling; say so in `notes` |
| A helper that names `401`/`403` (`raise_for_status`, a typed `HttpError4xx`) that the call site never reaches | List a code only if this call's own handler or wrapper names it |
| A status only mentioned in a comment, or `check_status=False` returning `{}` on any non-2xx | Not handled by name: `[]`, or `non-2XX` if the code treats every failure alike |
| Retry then throw on `429`/`503` (`axios-retry`) | Not handled unless the code also checks the status after the retries run out |
| A step-function or orchestrator-level `Catch` that routes every task to a failure handler | Global handling: not this call's. `[]` unless the call's own code names or catches a status |
| A status your own middleware produces (a 404 mapped by your controller, not returned by the provider) | Leave it out: it is not a provider response |

A `202` that carries a body is both a handled status (`handledStatuses: ["202"]`) and a place for reads (`responseFields: {"202": [...]}`).

`responseFields` and `passThrough` keys follow the same names: `202`, `2XX`, `4XX`, `non-2XX`. For two success codes pin `successStatus` to the main one and use the
specific status (`202`) for the other's body.

## Choosing inputs

- **Varied, with known values** (an enum, a union, a boolean): list the input with `values`.
- **Optional** (sometimes left out, or set only when a value exists): `optional: true`. A field a typed struct always
  serialises, even as `null` (Rust `Option` without `skip_serializing_if`), is not optional.
- **Always sent, free-form** (`page`, a user id, a token): list the name without `values`. It adds one item (Tested when any
  interaction sends it) and keeps the request-body warning quiet. Leave it out if you do not want it counted. A constant (`embed=entitlements`, `grant_type`, a client id from
  config, `isAdmin: false`) is not an input, in a query, a header or a body.
- **An Authorization header carrying a per-user token**: leave it out, as with any auth header sent on every call. List a
  header only when the code varies it among known values or sets it conditionally.
- **How items are counted.** Valid inputs counts one item per listed value (a boolean is two), and one item for each listed input
  that has no `values` (Tested when any interaction sends the key). `optional: true` adds no item of its own: it only feeds the
  present/absent axis of the pairwise suggestions, so an optional free-form input is one item.
- **Repeated or bracket keys** (`q[]pacticipant=...&q[]version=...`): use the key exactly as the pact sends it (`q[]pacticipant`).
- **A large typed request struct** (serde, DTO class): list the fields the code sets from varying data; leave constants out.
  You do not need to itemise every struct field. Valid inputs showing n/a (nothing listed) is acceptable: it means inputs
  were not recorded, not that nothing was sent. Name fields as they appear on the wire (a serde `rename`, a JSON key), not
  the language's field name.

## Choosing reads

- Follow a body until it is returned to a caller, sent on, or discarded. Fields read along the way (including inside a helper
  such as `paginate()`) are reads. When several callers read different fields, union what you find; if you could not follow
  every caller, list what you found and say so in `notes` (a partial list reports more over-specified fields than there are).
- **Part-read body** (the code reads `scope` and spreads the rest into its own response): list the fields it reads and set
  `passThrough`. **Mutated and sent on** (read, change, then PUT to another service): both as well.
- **Body that flows into templates or global data** (rendered later, read in many places): use `passThrough` and say so in
  `notes`. **A body forwarded whole into storage** (written to a table untouched): `passThrough` too.
- **A large shared client** (dozens of call sites): write every call with its `callSite`, `handledStatuses` (use `defaults` for
  one wrapper) and `tests`. Record reads for the calls you traced, and say in `notes` which you did not; a level with
  nothing recorded shows n/a, which is honest. Do not invent reads to fill it.
- **Partly traced reads.** When you could not trace every read of a large response (typed structs, many callers), do **not** leave
  the rest unlisted: over-specified observations will then name fields that are in fact used. Set `passThrough` for that status and
  note which reads you traced, or leave `responseFields` out so none are reported.
- **Typed deserialisation** (serde structs, DTO classes, zod, valibot): a field the type requires but the code never uses is
  not a read. List the fields the code uses after deserialisation and say so in `notes`.
- **Error branches that never reach the body** (axios rejects before the code looks): leave `responseFields` out for that
  status; use `readsNothing` on the status only when the code explicitly discards the error body.

## Situations

- **A method chosen at runtime** (`isNew ? post : put`): write two calls sharing the `callSite`.
- **One call site, several templates** (an optional trailing segment): write one call per template.
- **A provider reached through two hosts** under one pact provider name: one pair, calls listed with their own paths.
- **A public client method with no production caller**: include it if you consider the client the consumer; say so in `notes`.
- **Calls with no pact and no broker name**: pair them under the name the code or config implies and record the guess in
  `notes`. Do not invent a name that looks confirmed.
- **Message pacts** (events, queues): not supported by the consumer artifact. The script skips them and reports
  `notMeasured: messagePacts`. Do not list them in the manifest. For channel and message-variant coverage use the AsyncAPI
  path of `parse_pact_coverage.py` (see "AsyncAPI mode" in `SKILL.md`). A broker pact that mixes HTTP and message
  interactions is fine: the HTTP ones are measured and the messages are counted as skipped.
- **A client with a base path or host set in config** (not visible in the code): write the path as the pact has it
  (`/api/v2/users`). If the prefix cannot be seen, use the pact path and say in `notes` that the prefix is assumed.
- **Retry and pagination helpers** (`axios-retry`, `paginate`): not separate calls. The call stays one operation; fields the
  helper reads count as reads.
- **A unit test with a mocked client** as `nearestTest`: acceptable when there is no pact test; label the symbol and say so in
  `notes`. A mocked call spied on inside a pact test for another provider is not a `tests` entry for this pair.
- **Third-party SDKs and hosts outside the pair** (AWS SDK, Slack, Segment): leave out. A third-party host you were asked to
  measure, or that has a pact (`github-cognito-openid-wrapper -> GitHub.com`), is a pair like any other.
- **A per-tenant or runtime-built provider host** (`https://<tenant>.example.com`): one provider; use the closest broker
  pacticipant name or the name the code implies, and put the host pattern in `notes`.
- **Two hosts under one provider name** (`api.github.com` and `github.com`): one pair; the artifact has no host field, so put
  the host in each call's `notes`.
- **Several modules of one repo calling the same provider** with one pact test: one manifest under the pact's consumer name,
  calls from every module; say in `notes` that the modules were merged.
- **Public client methods with no production caller** (`version()`, `health()`): include them as calls, record nothing about
  reads and say in `notes` they have no caller. `readsNothing` means the code discards a body it awaited, not that nobody
  calls it.
- **A repo that is mostly a provider**: only outbound HTTP clients are consumer calls. A pact file with this repo as the
  provider is not a consumer pair.
- **A pact that expects a status the code does not handle** (a 409 the code never checks): it is reported as an
  `unhandledResponseStatus` observation, not as a response item.
- **Pacts for another commit**: the artifact records each pact's consumer version and sha256 under `source.pacts` and
  flags a mismatch with the manifest commit.

## Answers to questions discovery runs kept hitting

- **Paths**: relative to the repository root, including a monorepo subdirectory prefix (`app_saas/src/x.ts`).
- **`tool`**: free text naming what drafted the manifest (`ripwire`, `grep`, `manual`). It is not validated.
- **Several client classes, one provider**: merge them into one `calls` array. Calls with the same method and path
  (from any module) merge into one operation, and their `responseFields` are unioned.
- **Same method and path, different purpose** (`createUser` vs `createOrUpdate`): write both calls; they merge. A client
  method with no production caller is your call; say which in `notes`.
- **Array responses**: a top-level array body is written `[].login`. Observation paths print collapsed
  (`users.roles.name`); it is the same field as `users[].roles[].name`.
- **Body forwarded whole / a fixed literal query value** (`embed=entitlements`): list neither. Only inputs the code
  varies are measured, so a constant is not an input.
- **Shared handler** (a `fetch` wrapper that checks statuses for every call): list it under `handlers` on each call it
  serves; the same location is stored once.
- **Two success codes** (200 result or 202 poll): pin `successStatus: "200"` and list `"202"` in `handledStatuses`; reads for the poll body go under `responseFields` key `"202"`. A wrapper that throws on any non-2xx adds `non-2XX`; 5xx stays Excluded even then, unless a pact interaction returns it and the wrapper is `non-2XX`, in which case that interaction counts as Tested.
- **Which of `readsNothing` / `passThrough`.** Follow the body to where it ends. A client method that returns the body to a caller
  who awaits it and drops it is `readsNothing`; one whose caller returns it onward (to its own client, a queue, storage) is
  `passThrough`. Use the call whose code ends the body's life, and say which in `notes`. The choice matters: `readsNothing` reports
  every pact field as over-specified.
- **`readsNothing` and `passThrough` are per call.** `readsNothing` applies to the call's success status (and to a named status only when the code explicitly discards that error body).
- **`readsNothing` vs `passThrough`**: `readsNothing` if the call site discards the body, even when a helper parsed it;
  `passThrough` if the body is returned to a caller unread. Record it on the call that sends it on. For 204, use
  `readsNothing`.
- **Python module functions in `callSite.symbol`**: `module.function` (`pactflow.tenant`); methods are `Class.method`.
- **`commit`**: any unambiguous sha, short or full.
- **Test `line`**: the line of the `uponReceiving` call when there is one, otherwise the test's own line; `symbol` is the test name.
- **Test symbols**: the test's own name: the `it()`/`test()` title (JS), test function name (pytest, JUnit, Rust `#[tokio::test]` fn, with its line), or the `uponReceiving`
  line when there is none. Say which in `notes`. Match pact descriptions exactly (interpolated values resolved).
  `<description>#<providerState>` uses the provider state's `name`. When a test calls a helper that sets the description, point
  `symbol` at the test, and `line` at its `uponReceiving` line if there is one.
- **Where descriptions live**: `uponReceiving(...)`, or the object field / helper argument that sets `description`. Use
  the pact's resolved text as the `tests` key; read it from the pact file, not the template literal.
- **Stale pact** (interaction with no test in the repo): the script warns. Treat the pact as stale, not the code as
  untested, and say so in `notes`.
- **`passThrough` with `responseFields`**: both may be set. `responseFields` records what the code reads before the body is
  passed on; `passThrough` only stops over-specified-field observations for those statuses.
- **Runtime validators** (zod, valibot, pydantic, decorators): a field the code never reads outside validation is not a
  read. List only fields the code uses; say so in `notes`.
- **Typed-error wrappers** that name codes themselves (`HttpError4xx`): handled statuses are those the wrapper or the
  call site names; a bare 4xx/5xx class means `4XX` and Excluded 5xx.
- **Query built from an object** (`qs.stringify`, ternary tails): list the keys the code varies, with `optional: true`
  for keys it sometimes omits. A key sent on every call is not varied: leave it out. A constant auth header is not an input.
- **One endpoint reached through a shared helper** (a `tenant()` function calling three endpoints): the `callSite` is the line of each request inside it; give each call its own `line` where the helper builds it.
- **`defaults` carries `handledStatuses` and `handlers` only**, not `responseFields`: repeat error-body reads on each call that records
  reads. A call's own `handledStatuses` replaces the default, so re-list `4XX`/`non-2XX` when you add `202`.
- **A response header the code reads** (`X-Pactflow-Ai-Version`, a status carried in a header): there is no slot for it; say so in `notes`.
- **A scalar-array field** (`aiPermissions`, a list of strings): list the array name itself.
- **A wrapper that splits 4xx from 5xx** (reads the error body on 4xx, bails on anything else): `["4XX","non-2XX"]`; each is a separate
  response item, so two can be Not tested per operation.
- **A per-user context header always sent** (`x-pf-user-context`): leave it out, like any header sent on every call.
- **`callSite` when the request is made in a shared helper**: `symbol` is the endpoint method, `line` is the line in that method that
  delegates to the helper; list the helper under `handlers`.
- **Wrapper versus global catch**: a wrapper that throws on non-2xx makes `non-2XX`; a catch in a global dispatcher or error middleware
  that turns it into a reply is not this call's handling.
- **`consumer.repository`**: the remote URL if there is one, otherwise the repository name.
- **A specific status key must match what the pact returns.** Reads keyed `200` for a call whose pact returns `201` stay declared;
  use `2XX`/`success` for the success response, or the exact status.
- **A repo with only message pacts for a provider**: no manifest is needed. A manifest with `calls: []` is accepted and the artifact
  reports `notMeasured: messagePacts`.
- **A pact test that drives a different method than the production call** (`createUser` in tests, `createOrUpdateUser` in code): attribute the
  interaction to the test's call and say so in `notes`.
- **A 2xx body carrying an error** (`200` with `error=`): not expressible; say so in `notes`.
- **Optional path tail** (two templates): one call each, both with the same `callSite`.
- **Consumer name**: the name the pact test config uses, not the repo name.
- **Enumerating a large client**: a regex scan of call sites is fine; check multi-line templates and ternary path tails by hand.
- **No provider version on the broker** (or 404 on the contract): run without `--spec`. Pact-less providers: run with
  `--no-pacts` if the code calls them, skip providers the code does not call.
- **Pact version not in the local clone**: accept the `commitMismatch` warning; there is nothing to diff.
- **Named 5xx check** (`status >= 500` raised by name): `5XX` is not a supported entry, so use `non-2XX` and say so in `notes`.
- **Top-level array request body**: write `[].op`, as for responses.
- **`passThrough` when the downstream caller is outside the pair**: use `passThrough`.
- **Provider and consumer names**: copy the exact casing from the pact or broker (`Pactflow-Platform-Service-Organisation`).
- **Nested array members in `inputs.body`**: write them as in responses (`roles[].name`).
- **Optional request header** set only when a value exists (a token): `optional: true`.
- **One shared path serving several operations** (a generic `result<T>`): one call, fields unioned. Split it only if the
  code reads different fields per caller and you can name them.
- **Spec narrower than the pacts**: items outside the spec's declared codes are dropped from the responses level; the
  interactions stay listed as observations. Prefer no `--spec` over a consumer-filtered spec you have not verified.
- **A repo that is a consumer and a provider**: run once per consumer role, naming the consumer as the pact does.
- **Parent containers in `responseFields`**: list the leaf fields the code reads (`users[].id`), not the container
  (`users`). A listed parent marks its whole subtree as read and hides every over-specified field under it.
- **Reads in sibling processes** (a Step Functions state read by other lambdas in the same repo): count them as reads;
  they are the consumer's own code.
- **Retry-only statuses** (`axios-retry` on 504 or 429): not handled statuses, unless the code also checks them after
  the retries run out.
- **Guessed provider names**: call `list_pacticipants` and look for a near match first (`tenant-service` may be
  `pactflow-tenant-service` on the broker). Use the broker's name when it is clearly the same service; otherwise use the name
  the code implies, and say in `notes` that it is unconfirmed. The artifact does not publish that.
- **An OAuth or identity host** (`SBID`, an internal token endpoint): a host your organisation runs is a provider, so pair it
  (run `--no-pacts` when it has no pact). A public third-party service (GitHub, Auth0, Google) is left out.
- **Merging calls**: `responseFields` and `handledStatuses` are unioned across calls with the same method and path. A
  call's own `handledStatuses` or `handlers` replace `defaults`, they do not merge with them.
- **Provider names on the broker**: `list_pacticipants` shows what exists; a name that exists but has no integration
  with this consumer is still a guess. If the latest provider version has no contract (404), do not hunt other
  versions: run without `--spec`.
- **Which commit**: the manifest carries the commit of the code you read (`HEAD`), not the pact's consumer version.
- **A body only checked for truthiness**: reads nothing; use `readsNothing`.
- **Test descriptions set in helpers** (`expectErrorStatus(...)`): the `tests` key is still the pact's resolved
  description; point `symbol` at the test that calls the helper.
- **Several providers**: one manifest and one script run per pair. Name guessed providers in `notes`.
- **`notes`** (manifest-level or per call) is for the next reader: allowed, ignored by the script, never published.

## Getting pacts and a spec

- **Order of work.** Fetch the pact first, so the `tests` keys can be written once:
  `--fetch-only --broker-url URL --save-pacts DIR --consumer C --provider P` saves the pact, prints it as JSON with a
  `tests` map whose keys are the exact interaction descriptions (`<description>#<providerState>` where one repeats), and
  needs no manifest. Fill the values with test locations, then run the calculation with `--pacts DIR/*.json`.

- The PactFlow MCP returns only pact links. Let the script fetch them:
  `--broker-url "$PACT_BROKER_BASE_URL" --broker-token "$PACT_BROKER_TOKEN" --consumer C --provider P` (latest pact,
  read-only; add `--save-pacts DIR` to keep the pact file). Do not curl by hand.
- **An on-disk pact and a broker pact that differ**: prefer the one whose consumer version matches the manifest commit; if neither
  does (or the disk pact has no version), use the broker's latest and say in `notes` which you used and why. Never merge them.
- Pass the broker token through `PACT_BROKER_TOKEN`, not `--broker-token`: a flag shows in the process list.
- `--fetch-only` prints `savedTo` (the saved path); a pact saved this way and passed back with `--pacts` keeps `from: broker`. With no pact on the broker prints only a note on stderr and nothing on stdout: continue with a local pact or `--no-pacts`. When it finds one it prints `tests` with empty-string values: replace each with a test location object
  (`{"file": ..., "line": ..., "symbol": ...}`) in the manifest.
- A pact from another consumer version than the manifest commit gives a `commitMismatch` warning. Accept it and keep the
  manifest (discovery reads HEAD); the warning is for the reader. Re-discover only if the code changed in the area.
- The broker answering 404 for the pair is not an error: the script runs with no pacts and records a warning.
- No pacts at all: `--no-pacts` (every item is Not tested; that reflects missing pacts, not test quality).
- `list_pacticipants` can return hundreds of KB: let the tool save it to a file and filter with `jq` (`._embedded.pacticipants[].name`), do not read it whole. `get_pacticipant_network` on the consumer is a small alternative when you only need its neighbours.
- If the latest provider version is on a feature or renovate branch and has no contract (404), one try on the main-branch version is
  allowed; if that also 404s, run without `--spec`.
- A spec that is not on the broker (a local `openapi.yaml` in the repo or beside it) is acceptable only if you are sure it is the provider's contract; otherwise skip `--spec`.
- **When a spec is worth fetching.** Only when `successStatus` is unpinned and the code has no status checks (if the code pins the success and checks statuses, skip it). With
  handled statuses and reads coming from the code, a spec changes no totals (a 290KB contract is a lot to carry for
  nothing).
- No spec: try `get_bdct_provider_contract` once; on 404 or no provider version, run without `--spec`. A BDCT result saved by the MCP
  holds the OAS text at `_embedded.providerContract.content`: extract it with `jq -r` (YAML or JSON), do not hand-trim it.
  A result returned inline (no saved file) is
  not worth retyping: skip `--spec`. The spec only adds detail; operation, response and input totals come from the code
  and the pacts, so skipping it is acceptable. A spec version that differs from the pacts' is fine: the spec only adds detail to operations the code calls.
- On-disk pacts can sit deeper than `pacts/` (`pacts/v2/`, `target/pacts/`, `accord-cli/target/pacts/`): search by name, not
  only by the standard folders. Run `consumer_coverage.py` with absolute paths from any directory.
- Discovery tooling: ripwire or a code-intelligence tool is preferred, but plain `grep` and reading the client are fine for a
  small project; write `tool: "manual"` and cross-check any zero hit.
- Folders may hold pacts for other consumers or providers; the script skips them by name and lists them under
  `source.pactsSkipped` (stderr too). They are not warnings.
- Defaults: `--locations full`; no `--exclude-statuses` (3xx, 5xx, other ranges and `default` are Excluded by the range rules). Output goes to stdout unless `--out` is given.
- A pact with no consumer version (a local file from a Rust or Go pact run) cannot be checked against the commit: the script
  warns that staleness is unknown. If the pact predates the code, say so in `notes`.

## Script checks

`consumer_coverage.py` lists in the artifact's `warnings`: unknown manifest keys (they are ignored, not guessed at), template syntax in a path, a
`callSite` without file, line or symbol, `tests` keys that match no interaction, interactions with no `tests` entry, pacts built
from another commit, pacts with no consumer version (staleness unknown), and pact request-body fields the manifest does not list
for an operation that lists body inputs, one grouped warning per operation. Constants the code always sends (`grant_type`, `isAdmin: false`) are fine to leave out; a field the code never sends is a pact/code mismatch. Nested names count for their parent (`members[].email` covers `members`). The summary on stderr also
prints `Items without derivedFrom: N of M`: that is the item count, and the check for `derivedFrom`. The artifact is validated against the schema on every run and is never written when invalid (exit 2): fix the manifest field named in the error and rerun until the run prints `schema check: valid`. `--no-pacts` together with `--pacts` ignores the pacts and says so. The stderr summary prints the first five warnings and the observation kinds. A malformed manifest prints `consumer coverage skipped, NO artifact written` and still exits 0; read stderr.
