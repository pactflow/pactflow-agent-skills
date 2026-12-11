import json
import pathlib

import consumer_coverage as cc
import pytest

FIX = pathlib.Path(__file__).parent / "fixtures" / "consumer"
REFS = pathlib.Path(__file__).parents[2] / "references"
SCHEMA = REFS / "coverage-artifact-1.0.0.schema.json"
SAMPLES = sorted((REFS / "samples").glob("consumer-coverage-artifact-sample*.json"))


def run(manifest, pact, spec=None, mode="full", **kw):
    m = json.loads((FIX / manifest).read_text())
    ixs, infos = cc.load_pacts([str(FIX / pact)])
    info, ops = cc.load_spec_operations(str(FIX / spec)) if spec else (None, None)
    return cc.build_artifact(m, ixs, info, ops, mode, pact_meta=infos, **kw)


@pytest.fixture
def checkout():
    return run("checkout-manifest.json", "checkout-product-api.pact.json", "product-api.openapi.yaml")


@pytest.fixture
def mobile():
    return run("mobile-manifest.json", "mobile-loyalty-api.pact.json", mode="hashed")


def ev(i):
    return i["provenance"]["evidence"]


def items(a, level):
    return [i for o in a["operations"] for i in o["items"] if i["level"] == level]


def test_code_sets_denominator_spec_only_op_not_added(checkout):
    ids = {o["id"] for o in checkout["operations"]}
    assert "GET /orders/{id}" not in ids  # in the spec, never called by the code
    assert ids == {"GET /products/{id}", "GET /products", "POST /orders"}
    assert {o["matchedBy"] for o in checkout["operations"]} == {"spec"}


def test_responses_handled_model_with_explicit_exclusions(checkout):
    by_status = {i["status"]: i for i in items(checkout, "response") if i["id"].startswith("GET /products/{id}")}
    assert ev(by_status["404"]) == "asserted"
    for s in ("503", "5XX", "default"):
        assert ev(by_status[s]) == "waived" and by_status[s]["provenance"]["waiver"]["reason"]
    # 422 is handled in code but no interaction covers it -> Not tested; 400 is spec-only -> absent
    states = {i["id"]: ev(i) for i in items(checkout, "response")}
    assert states["POST /orders#response:422"] == "declared"
    assert "GET /products#response:400" not in states


def test_unresolved_call_and_interaction_named_not_dropped(checkout):
    kinds = sorted(u["kind"] for u in checkout["unresolved"])
    assert kinds == ["call", "interaction"]
    assert checkout["totals"]["unresolved"] == 2
    assert all(u["reason"] for u in checkout["unresolved"])


def test_over_specified_field_is_observation_not_item(checkout):
    assert [o["field"] for o in checkout["observations"]] == ["sku"]
    assert not any("sku" in i["id"] for o in checkout["operations"] for i in o["items"])


def test_invalid_inputs_not_measured(checkout):
    assert checkout["totals"]["inputs"]["invalid"] is None


def test_totals_match_items(checkout, mobile):
    for a in (checkout, mobile):
        for name, level in (
            ("operations", "operation"),
            ("responses", "response"),
            ("responseFields", "responseField"),
            ("inputResponse", "inputResponse"),
        ):
            t, its = a["totals"][name], items(a, level)
            assert t["total"] == len(its)
            for kind in ("asserted", "declared", "waived"):
                assert t[kind] == sum(ev(i) == kind for i in its)
            assert t["observed"] == {"failing": 0, "implicit": 0}  # a consumer never writes observed
        v = items(a, "validInput")
        assert a["totals"]["inputs"]["valid"]["total"] == len(v)
        assert a["totals"]["operations"]["total"] == len(a["operations"])


def test_every_operation_has_exactly_one_operation_item(checkout, mobile):
    for a in (checkout, mobile):
        for o in a["operations"]:
            [op_item] = [i for i in o["items"] if i["level"] == "operation"]
            assert op_item["id"] == o["id"]


def test_artifact_carries_no_states_or_percentages(checkout, mobile):
    def walk(x):
        if isinstance(x, dict):
            assert not {"state", "percent", "excludedReason"} & x.keys()
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(checkout)
    walk(mobile)


def test_summary_derives_percent_from_evidence(checkout):
    t = checkout["totals"]["responses"]
    pct = cc._pct(t)
    assert pct == round(100 * t["asserted"] / (t["total"] - t["waived"]), 1)
    assert f"{pct}%" in cc.format_summary(checkout)


def test_pairwise_only_where_code_varies_inputs_and_skips_covered_pairs(checkout):
    op = next(o for o in checkout["operations"] if o["id"] == "GET /products")
    arr = op["suggestions"]["coveringArray"]
    assert arr["truncated"] is False
    assert {"query:category": "books", "query:sort": "price"} not in arr["rows"]  # already in a pact
    assert len(arr["rows"]) == 3  # 3 uncovered pairs, each needs a row here
    assert all("suggestions" not in o for o in checkout["operations"] if o["id"] != "GET /products")


def test_pairwise_cap_reports_truncation():
    params = {"a": ["1", "2", "3"], "b": ["x", "y", "z"]}
    rows, truncated = cc.covering_array(params, set(), cap=2)
    assert len(rows) == 2 and truncated is True
    rows, truncated = cc.covering_array(params, set(), cap=20)
    assert len(rows) == 3 + 3 + 3 and truncated is False


def test_no_spec_mode_still_counts_operations(mobile):
    assert "specification" not in mobile["source"]
    assert {o["matchedBy"] for o in mobile["operations"]} == {"code"}
    assert cc._pct(mobile["totals"]["operations"]) == 50.0
    # success is "any 2xx" when neither manifest nor spec names one
    assert any(i["id"].endswith("response:2XX") for i in items(mobile, "response"))


def test_locations_modes(checkout):
    full = checkout["locations"]
    assert any("file" in loc and "symbol" in loc for loc in full.values())
    hashed = run("checkout-manifest.json", "checkout-product-api.pact.json", mode="hashed")["locations"]
    assert hashed and all(set(loc) <= {"kind", "commit", "hash", "fileHash", "symbolHash"} for loc in hashed.values())
    none = run("checkout-manifest.json", "checkout-product-api.pact.json", mode="none")
    assert "locations" not in none
    assert not any(i.get("derivedFrom") or i.get("nearestTests") for o in none["operations"] for i in o["items"])
    assert "location" not in json.dumps(none["unresolved"])


def test_never_publishes_code_text(checkout):
    assert "body" not in json.dumps(checkout["locations"]).lower()


def test_same_inputs_same_output():
    a = run("checkout-manifest.json", "checkout-product-api.pact.json", "product-api.openapi.yaml")
    b = run("checkout-manifest.json", "checkout-product-api.pact.json", "product-api.openapi.yaml")
    assert json.dumps(a) == json.dumps(b)


def test_policy_exclude_statuses():
    a = run("checkout-manifest.json", "checkout-product-api.pact.json", exclude_statuses=["404"])
    s = next(i for i in items(a, "response") if i["id"] == "GET /products/{id}#response:404")
    assert ev(s) == "waived" and "excludeStatuses" in s["provenance"]["waiver"]["reason"]
    assert a["policy"]["excludeStatuses"] == ["404"]


@pytest.mark.parametrize("argv", [["--manifest", "/does/not/exist.json", "--pacts", "x"], ["--bogus"]])
def test_cli_always_exits_zero(argv, capsys):
    assert cc.main(argv) == 0


def test_cli_writes_artifact(tmp_path):
    out = tmp_path / "a.json"
    rc = cc.main(
        [
            "--manifest",
            str(FIX / "mobile-manifest.json"),
            "--pacts",
            str(FIX / "mobile-loyalty-api.pact.json"),
            "--out",
            str(out),
            "--quiet",
            "--locations",
            "hashed",
        ]
    )
    assert rc == 0 and json.loads(out.read_text())["participant"]["role"] == "consumer"


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda p: p.name)
def test_samples_validate_against_schema(sample):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(json.loads(sample.read_text()), schema)


def test_schema_rejects_malformed_artifacts(checkout):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    validator = jsonschema.Draft202012Validator(schema)
    assert not list(validator.iter_errors(checkout))
    bad_state = json.loads(json.dumps(checkout))
    bad_state["operations"][0]["items"][0]["provenance"]["evidence"] = "passing"
    no_reason = json.loads(json.dumps(checkout))
    excluded = next(i for o in no_reason["operations"] for i in o["items"] if i["provenance"]["evidence"] == "waived")
    del excluded["provenance"]["waiver"]
    missing = {k: v for k, v in checkout.items() if k != "totals"}
    for bad in (bad_state, no_reason, missing):
        assert list(validator.iter_errors(bad))


def test_samples_are_regenerated_from_fixtures(checkout, mobile):
    by_name = {p.name: json.loads(p.read_text()) for p in SAMPLES}
    assert by_name["consumer-coverage-artifact-sample-1.0.0.json"] == checkout
    assert by_name["consumer-coverage-artifact-sample-no-spec-1.0.0.json"] == mobile


def test_h8_example_four_interactions_cover_every_pair():
    """sort in {price,name}, inStock present/absent, handled 200 and 404 -> 4 rows, not 8."""
    manifest = {
        "commit": "c1",
        "calls": [
            {
                "method": "GET",
                "path": "/products",
                "successStatus": "200",
                "handledStatuses": ["404"],
                "inputs": {
                    "parameters": [
                        {"name": "sort", "in": "query", "values": ["price", "name"]},
                        {"name": "inStock", "in": "query", "optional": True},
                    ]
                },
            }
        ],
    }
    arr = cc.build_artifact(manifest, [])["operations"][0]["suggestions"]["coveringArray"]
    assert arr["parameters"] == ["query:inStock", "query:sort", "response"]
    assert len(arr["rows"]) == 4 and arr["truncated"] is False
    pairs = {(a, b) for r in arr["rows"] for a, b in __import__("itertools").combinations(sorted(r.items()), 2)}
    assert len(pairs) == 12  # 2x2 + 2x2 + 2x2 pairs, all covered


def test_provider_samples_validate_against_schema():
    import json
    from pathlib import Path

    jsonschema = pytest.importorskip("jsonschema")
    refs = Path(__file__).resolve().parents[2] / "references"
    schema = json.loads((refs / "coverage-artifact-1.0.0.schema.json").read_text())
    for path in sorted((refs / "samples" / "provider").glob("*.json")):
        jsonschema.Draft202012Validator(schema).validate(json.loads(path.read_text()))


def test_cli_exits_zero_when_output_cannot_be_written(tmp_path, capsys):
    out = tmp_path / "missing-dir" / "artifact.json"
    argv = ["--manifest", str(FIX / "checkout-manifest.json"), "--pacts", str(FIX / "checkout-product-api.pact.json")]
    assert cc.main([*argv, "--out", str(out), "--quiet"]) == 0
    assert not out.exists()
    assert "consumer coverage skipped" in capsys.readouterr().err


def test_covering_array_reports_truncated_when_candidate_pool_is_cut(monkeypatch):
    params = {f"p{i}": ["a", "b", "c"] for i in range(6)}  # 729 candidate rows
    rows, truncated = cc.covering_array(params, set(), cap=10_000)
    assert truncated is False  # full pool: every pair gets covered
    monkeypatch.setattr(cc, "MAX_CANDIDATES", 3)  # a pool too small to cover every pair
    rows, truncated = cc.covering_array(params, set(), cap=10_000)
    assert truncated is True
    assert rows


def _ix(query=None, status=200, description="d"):
    return {
        "pact": "p.json",
        "description": description,
        "providerStates": [],
        "method": "GET",
        "path": "/products",
        "query": query or {},
        "headers": {},
        "reqBody": None,
        "status": status,
        "respBody": None,
    }


_CROSS_MANIFEST = {
    "commit": "c1",
    "calls": [
        {
            "method": "GET",
            "path": "/products",
            "successStatus": "200",
            "inputs": {
                "parameters": [
                    {"name": "sort", "in": "query", "values": ["price", "name"]},
                    {"name": "inStock", "in": "query", "optional": True},
                ]
            },
        }
    ],
}


def test_h8_measured_cross_coverage_for_consumers():
    a = cc.build_artifact(_CROSS_MANIFEST, [_ix({"sort": ["price"], "inStock": ["true"]}), _ix({"sort": ["name"]})])
    cross = a["operations"][0]["crossCoverage"]
    assert cross["strength"] == 2
    [pair] = cross["fieldPairs"]
    assert pair["fields"] == ["query:inStock", "query:sort"] and pair["total"] == 4
    assert {tuple(c["values"]) for c in pair["covered"]} == {("present", "price"), ("absent", "name")}
    assert all(c["provenance"]["evidence"] == "asserted" and c["tests"] for c in pair["covered"])
    assert (cross["totals"]["asserted"], cross["totals"]["declared"], cc._pct(cross["totals"])) == (2, 2, 50.0)
    assert a["crossCoverage"]["totals"] == cross["totals"]  # report level sums the operations


def test_cross_coverage_left_out_when_code_does_not_vary_inputs():
    manifest = {"commit": "c1", "calls": [{"method": "GET", "path": "/products", "successStatus": "200"}]}
    a = cc.build_artifact(manifest, [_ix()])
    assert "crossCoverage" not in a["operations"][0] and "crossCoverage" not in a


def test_hashed_locations_carry_file_and_symbol_hashes(checkout, mobile):
    for loc in mobile["locations"].values():
        assert {"kind", "commit", "hash", "fileHash"} <= set(loc) and "file" not in loc and "symbol" not in loc
    full = next(iter(checkout["locations"].values()))
    assert "fileHash" not in full and "symbolHash" not in full
    m = json.loads((FIX / "mobile-manifest.json").read_text())
    call = next(c for c in m["calls"] if c.get("callSite"))["callSite"]
    hashed = [loc for loc in mobile["locations"].values() if loc["kind"] == "call-site"]
    assert cc._sha(call["file"]) in {loc["fileHash"] for loc in hashed}
    assert cc._sha(call["symbol"]) in {loc["symbolHash"] for loc in hashed}


def test_config_hash_recorded_and_changes_with_policy():
    a = cc.build_artifact(_CROSS_MANIFEST, [])
    b = cc.build_artifact(_CROSS_MANIFEST, [], exclude_statuses=["418"])
    ha, hb = a["source"]["analysis"]["configSha256"], b["source"]["analysis"]["configSha256"]
    assert len(ha) == 64 and ha != hb
    assert ha == cc.build_artifact(_CROSS_MANIFEST, [])["source"]["analysis"]["configSha256"]


def test_verification_links_are_attached_and_do_not_change_coverage():
    plain = cc.build_artifact(_CROSS_MANIFEST, [_ix({"sort": ["price"]}, description="list")])
    linked = cc.build_artifact(
        _CROSS_MANIFEST,
        [_ix({"sort": ["price"]}, description="list")],
        verifications={"p.json#list": "https://broker/verification/1"},
    )
    refs = [r for o in linked["operations"] for i in o["items"] for r in i.get("tests", [])]
    assert refs and all(r["verification"] == "https://broker/verification/1" for r in refs)
    assert plain["totals"] == linked["totals"]


def test_verifications_flag_reads_json_file(tmp_path):
    v = tmp_path / "v.json"
    v.write_text(json.dumps({"a request for product 1": "https://broker/v/9"}))
    out = tmp_path / "a.json"
    args = ["--manifest", str(FIX / "checkout-manifest.json"), "--pacts", str(FIX / "checkout-product-api.pact.json")]
    assert cc.main([*args, "--verifications", str(v), "--out", str(out), "--quiet"]) == 0
    assert "https://broker/v/9" in out.read_text()


# ─── Rule H alignment round 2: fixes found by running the skill on nine projects ───────────────


def mk_ix(
    method="GET", path="/products", status=200, query=None, headers=None, req=None, resp=None, desc="d", states=None
):
    return {
        "pact": "p.json",
        "description": desc,
        "providerStates": states or [],
        "method": method,
        "path": path,
        "query": query or {},
        "headers": headers or {},
        "reqBody": req,
        "status": status,
        "respBody": resp,
    }


def call(path="/products", method="GET", **kw):
    site = {"file": "src/a.ts", "line": 3, "symbol": "load"}
    return {"method": method, "path": path, "callSite": site, "successStatus": "200", **kw}


def build(calls, ixs, tests=None, **kw):
    manifest = {"commit": "c1", "calls": calls, "tests": tests or {}}
    return cc.build_artifact(manifest, ixs, **kw)


def resp_items(a):
    return {i["label"]: i for o in a["operations"] for i in o["items"] if i["level"] == "response"}


def test_handled_4xx_class_is_tested_by_any_client_error_interaction():
    a = build([call(handledStatuses=["4XX", "5XX"])], [mk_ix(), mk_ix(status=404, desc="missing")])
    items = resp_items(a)
    assert items["4XX handled response"]["provenance"]["evidence"] == "asserted"
    assert items["5XX handled response"]["provenance"]["evidence"] == "waived"  # 5xx stays Excluded (Rule H5)


def test_blanket_non_2xx_handling_is_tested_by_any_error_interaction():
    covered = build([call(handledStatuses=["non-2XX"])], [mk_ix(), mk_ix(status=422, desc="bad")])
    assert resp_items(covered)["non-2XX handled response"]["provenance"]["evidence"] == "asserted"
    uncovered = build([call(handledStatuses=["non-2XX"])], [mk_ix()])
    assert resp_items(uncovered)["non-2XX handled response"]["provenance"]["evidence"] == "declared"


def test_headers_inputs_are_measured_and_unknown_keys_warn():
    c = call(inputs={"headers": [{"name": "x-api-key"}], "bogus": []})
    a = build([c], [mk_ix(headers={"x-api-key": "k"})])
    item = next(i for o in a["operations"] for i in o["items"] if i["id"].endswith("input:header:x-api-key"))
    assert item["provenance"]["evidence"] == "asserted"
    assert any("unknown inputs key 'bogus'" in w for w in a["warnings"])


def test_tests_map_can_key_by_provider_state_and_item_ids_stay_unique():
    ixs = [mk_ix(desc="a request", states=["ok"]), mk_ix(status=404, desc="a request", states=["gone"])]
    tests = {
        "a request#ok": {"file": "t.ts", "line": 10, "symbol": "ok"},
        "a request#gone": {"file": "t.ts", "line": 20, "symbol": "gone"},
    }
    a = build([call()], ixs, tests)
    lines = sorted(loc["line"] for loc in a["locations"].values() if loc["kind"] == "test")
    assert lines == [10, 20]
    ids = [i["id"] for o in a["operations"] for i in o["items"]]
    assert len(ids) == len(set(ids))


def test_pass_through_and_reads_nothing_control_observations():
    body = {"id": 1, "extra": 2}
    plain = build([call()], [mk_ix(resp=body)])
    forwarded = build([call(passThrough=True)], [mk_ix(resp=body)])
    nothing = build([call(readsNothing=True)], [mk_ix(resp=body)])
    assert plain["observations"] == [] and forwarded["observations"] == []  # unknown reads / forwarded: no claim
    assert {o["field"] for o in nothing["observations"]} == {"id", "extra"}


def test_over_specified_fields_are_found_at_any_depth():
    body = {"users": [{"id": 1, "roles": [{"name": "a"}]}]}
    assert cc._over_specified(body, {"users.id"}) == ["users.roles"]
    assert cc._over_specified(body, {"users"}) == []
    assert cc._over_specified(body, set()) == ["users"]


def test_pact_status_the_code_does_not_handle_is_an_observation():
    a = build([call()], [mk_ix(), mk_ix(status=400, desc="bad token")])
    kinds = [(o["kind"], o["status"]) for o in a["observations"]]
    assert ("unhandledResponseStatus", "400") in kinds and len(kinds) == 1


def test_form_urlencoded_request_bodies_are_parsed_into_fields():
    part = {"headers": {"Content-Type": ["application/x-www-form-urlencoded"]}, "body": "a=1&b=two&a=3"}
    assert cc._body_of(part, False) == {"a": ["1", "3"], "b": "two"}
    c = call("/token", "POST", inputs={"body": [{"name": "grant_type"}, {"name": "code"}]})
    ix = mk_ix("POST", "/token", req={"grant_type": "authorization_code", "code": "x"})
    a = build([c], [ix])
    states = {i["label"]: ev(i) for o in a["operations"] for i in o["items"] if i["level"] == "validInput"}
    assert set(states.values()) == {"asserted"}


def test_any_documented_2xx_the_pact_returns_is_the_success_response(tmp_path):
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "openapi: 3.0.0\ninfo: {title: t, version: '1'}\n"
        "paths:\n  /jobs:\n    post:\n      responses:\n        '200': {}\n        '202': {}\n"
    )
    info, ops = cc.load_spec_operations(str(spec))
    c = call("/jobs", "POST")
    del c["successStatus"]
    a = build([c], [mk_ix("POST", "/jobs", status=202)], spec_info=info, spec_ops=ops)
    assert resp_items(a)["202 success response"]["provenance"]["evidence"] == "asserted"


def test_success_key_aliases_merge_into_one_field_item():
    calls = [call(responseFields={"200": ["id"]}), call(responseFields={"2XX": ["id"]})]
    a = build(calls, [mk_ix(resp={"id": 1})])
    ids = [i["id"] for o in a["operations"] for i in o["items"] if i["level"] == "responseField"]
    assert ids == ["GET /products#field:200:id"]


def test_path_parameters_are_not_counted_as_valid_inputs():
    c = call("/products/{id}", inputs={"parameters": [{"name": "id", "in": "path"}]})
    a = build([c], [mk_ix(path="/products/7")])
    assert a["totals"]["inputs"]["valid"]["total"] == 0


def test_shared_handler_is_one_location_across_operations():
    handler = {"file": "src/h.ts", "line": 9, "symbol": "check"}
    a = build([call("/a", handlers=[handler]), call("/b", handlers=[handler])], [])
    assert sum(1 for loc in a["locations"].values() if loc["kind"] == "handler") == 1


def test_warnings_for_template_paths_thin_call_sites_and_test_keys():
    thin = {"method": "GET", "path": "/x/${id}", "callSite": {"file": "src/a.ts", "line": 1}}
    a = build([thin], [mk_ix(path="/x/1")], {"never used": {"file": "t.ts", "line": 1, "symbol": "s"}})
    text = " | ".join(a["warnings"])
    assert "template syntax" in text and "callSite lacks symbol" in text
    assert "tests key 'never used' matches no pact interaction" in text
    assert "no tests entry" in text


def test_summary_checks_report_locations_and_why_fields_are_na():
    a = build([call()], [mk_ix()])
    summary = cc.format_summary(a)
    assert "Locations:" in summary and "Items without derivedFrom: 0 of" in summary
    assert "Response fields n/a" in summary


def _write_pact(tmp_path, name, consumer="app", provider="svc", version=None, messages=0):
    pact = {
        "consumer": {"name": consumer},
        "provider": {"name": provider},
        "interactions": [
            {"description": "list", "request": {"method": "GET", "path": "/products"}, "response": {"status": 200}}
        ],
    }
    if messages:
        pact["messages"] = [{"description": "event"}] * messages
    if version:
        pact["_links"] = {"pb:consumer-version": {"name": version}}
    path = tmp_path / name
    path.write_text(json.dumps(pact))
    return str(path)


def _manifest_file(tmp_path, provider="svc"):
    m = {"commit": "abc1234", "consumer": {"name": "app"}, "provider": {"name": provider}, "calls": [call()]}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(m))
    return str(path)


def test_pact_provenance_records_version_and_flags_a_commit_mismatch(tmp_path):
    pact = _write_pact(tmp_path, "p.json", version="ffff999", messages=2)
    out = tmp_path / "a.json"
    assert cc.main(["--manifest", _manifest_file(tmp_path), "--pacts", pact, "--out", str(out), "--quiet"]) == 0
    a = json.loads(out.read_text())
    [info] = a["source"]["pacts"]
    assert info["consumerVersion"] == "ffff999" and info["commitMismatch"] is True and len(info["sha256"]) == 64
    assert a["notMeasured"][0]["reason"] == "messagePacts"
    assert any("not the manifest commit" in w for w in a["warnings"])


def test_pacts_for_another_provider_are_skipped(tmp_path, capsys):
    mine = _write_pact(tmp_path, "mine.json")
    other = _write_pact(tmp_path, "other.json", provider="different")
    out = tmp_path / "a.json"
    cc.main(["--manifest", _manifest_file(tmp_path), "--pacts", mine, other, "--out", str(out), "--quiet"])
    a = json.loads(out.read_text())
    assert [p["name"] for p in a["source"]["pacts"]] == ["mine.json"]
    assert "other.json skipped" in capsys.readouterr().err


def test_no_pacts_mode_needs_no_pacts_flag_and_stays_quiet(tmp_path, capsys):
    out = tmp_path / "a.json"
    assert cc.main(["--manifest", _manifest_file(tmp_path), "--no-pacts", "--out", str(out), "--quiet"]) == 0
    assert json.loads(out.read_text())["totals"]["operations"]["asserted"] == 0
    assert "no pact files matched" not in capsys.readouterr().err
    cc.main(["--manifest", _manifest_file(tmp_path), "--out", str(out), "--quiet"])
    assert "no pact files matched" in capsys.readouterr().err


class _Response:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_broker_fetch_reads_the_latest_pact_and_records_it(tmp_path, monkeypatch):
    seen = {}
    pact = json.loads(Path_read(_write_pact(tmp_path, "src.json", version="abc1234")))

    def fake_urlopen(request, timeout=0):
        seen["url"], seen["auth"] = request.full_url, request.get_header("Authorization")
        return _Response(json.dumps(pact).encode())

    monkeypatch.setattr(cc.urllib.request, "urlopen", fake_urlopen)
    out = tmp_path / "a.json"
    argv = [
        "--manifest",
        _manifest_file(tmp_path),
        "--broker-url",
        "https://b.example/",
        "--broker-token",
        "T",
        "--quiet",
    ]
    assert cc.main([*argv, "--out", str(out)]) == 0
    assert seen["url"] == "https://b.example/pacts/provider/svc/consumer/app/latest" and seen["auth"] == "Bearer T"
    a = json.loads(out.read_text())
    assert a["source"]["pacts"][0]["from"] == "broker" and "commitMismatch" not in a["source"]["pacts"][0]
    assert a["totals"]["operations"]["asserted"] == 1
    assert cc.main([*argv, "--out", str(out), "--save-pacts", str(tmp_path / "kept")]) == 0
    assert json.loads((tmp_path / "kept" / "app-svc.json").read_text()) == pact
    assert json.loads(out.read_text())["warnings"] == [] or isinstance(json.loads(out.read_text())["warnings"], list)


def test_broker_404_runs_with_no_pacts_and_says_so(tmp_path, monkeypatch):
    def fake_urlopen(request, timeout=0):
        raise cc.urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(cc.urllib.request, "urlopen", fake_urlopen)
    out = tmp_path / "n.json"
    argv = ["--manifest", _manifest_file(tmp_path), "--broker-url", "https://b.example", "--broker-token", "T"]
    assert cc.main([*argv, "--quiet", "--out", str(out)]) == 0
    artifact = json.loads(out.read_text())
    assert artifact["totals"]["operations"]["asserted"] == 0
    assert any("broker has no pact" in w for w in artifact["warnings"])


def test_manifest_defaults_fill_handled_statuses_and_handlers(tmp_path):
    manifest = json.loads(Path_read(_manifest_file(tmp_path)))
    for call in manifest["calls"]:
        call.pop("handledStatuses", None)
        call.pop("handlers", None)
    manifest["defaults"] = {
        "handledStatuses": ["non-2XX"],
        "handlers": [{"file": "src/http.ts", "line": 5, "symbol": "fetch"}],
    }
    path = tmp_path / "with-defaults.json"
    path.write_text(json.dumps(manifest))
    out = tmp_path / "d.json"
    assert cc.main(["--manifest", str(path), "--no-pacts", "--quiet", "--out", str(out)]) == 0
    artifact = json.loads(out.read_text())
    assert any("http.ts" in str(loc) for loc in artifact["locations"].values())
    assert not any("defaults" in w for w in artifact["warnings"])


def test_top_level_array_field_has_no_leading_dot(tmp_path):
    manifest = json.loads(Path_read(_manifest_file(tmp_path)))
    manifest["calls"][0]["responseFields"] = {"200": ["[].login"]}
    path = tmp_path / "arr.json"
    path.write_text(json.dumps(manifest))
    out = tmp_path / "o.json"
    assert cc.main(["--manifest", str(path), "--no-pacts", "--quiet", "--out", str(out)]) == 0
    ids = [i["id"] for op in json.loads(out.read_text())["operations"] for i in op["items"]]
    assert any(i.endswith("field:200:login") for i in ids) and not any(".login" in i and ":." in i for i in ids)


def test_boolean_body_values_match_lowercase_manifest_text():
    assert cc._scalar(True) == "true" and cc._scalar(False) == "false" and cc._scalar(3) == "3"
    ix = {"reqBody": {"active": True}, "query": {}, "headers": {}}
    assert cc._ix_sends(ix, "body:active", "true")
    assert not cc._ix_sends(ix, "body:active", "false")


def test_top_level_array_body_paths_match():
    assert cc._get_path([{"op": "remove", "value": {"uuid": "u"}}], "[].op") == (True, "remove")
    assert cc._get_path([{"op": "remove", "value": {"uuid": "u"}}], "[].value.uuid") == (True, "u")
    assert cc._get_path([{"op": "remove"}], "op") == (True, "remove")
    assert cc._get_path([], "[].op")[0] is False


def Path_read(path):
    return open(path).read()


def test_strict_exits_one_on_failure_default_exits_zero(tmp_path):
    missing = str(tmp_path / "nope.json")
    assert cc.main(["--manifest", missing, "--no-pacts", "--quiet"]) == 0
    assert cc.main(["--manifest", missing, "--no-pacts", "--quiet", "--strict"]) == 1


def test_schema_check_always_runs_without_the_flag(tmp_path, capsys):
    pytest.importorskip("jsonschema")
    out = tmp_path / "a.json"
    rc = cc.main(["--manifest", _manifest_file(tmp_path), "--no-pacts", "--out", str(out), "--quiet"])
    assert rc == 0 and out.exists()
    assert "schema check: valid" in capsys.readouterr().err


def test_invalid_artifact_is_never_written_and_exits_2(tmp_path, capsys, monkeypatch):
    pytest.importorskip("jsonschema")
    real = cc.build_artifact

    def broken(*a, **k):
        art = real(*a, **k)
        del art["schemaVersion"]
        art["operations"][0]["items"][0]["provenance"]["evidence"] = "tested"
        return art

    monkeypatch.setattr(cc, "build_artifact", broken)
    out = tmp_path / "a.json"
    rc = cc.main(["--manifest", _manifest_file(tmp_path), "--no-pacts", "--out", str(out), "--quiet"])
    err = capsys.readouterr().err
    assert rc == 2 and not out.exists()
    assert "INVALID, NO artifact written" in err and "schemaVersion" in err and "run the script again" in err


def test_invalid_artifact_exits_2_even_without_strict_and_writes_nothing_to_stdout(tmp_path, capsys, monkeypatch):
    pytest.importorskip("jsonschema")
    real = cc.build_artifact
    monkeypatch.setattr(cc, "build_artifact", lambda *a, **k: {**real(*a, **k), "participant": {"role": "x"}})
    assert cc.main(["--manifest", _manifest_file(tmp_path), "--no-pacts", "--quiet"]) == 2
    assert capsys.readouterr().out == ""


def test_check_flag_is_still_accepted(tmp_path, capsys):
    pytest.importorskip("jsonschema")
    rc = cc.main(
        ["--manifest", _manifest_file(tmp_path), "--no-pacts", "--out", str(tmp_path / "a.json"), "--check", "--quiet"]
    )
    assert rc == 0 and "schema check: valid" in capsys.readouterr().err


def test_spec_is_recorded_with_file_name_and_hash(tmp_path):
    spec = tmp_path / "provider.yaml"
    spec.write_text("openapi: 3.0.0\ninfo: {title: T, version: '1'}\npaths: {}\n")
    info, _ = cc.load_spec_operations(str(spec))
    assert info["file"] == "provider.yaml" and len(info["sha256"]) == 64


def test_skipped_pacts_are_not_artifact_warnings(tmp_path, capsys):
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"consumer": {"name": "x"}, "provider": {"name": "y"}, "interactions": []}))
    out = tmp_path / "a.json"
    cc.main(["--manifest", str(FIX / "checkout-manifest.json"), "--pacts", str(other), "--out", str(out), "--quiet"])
    art = json.loads(out.read_text())
    assert any("other.json skipped" in s for s in art["source"]["pactsSkipped"])
    assert not any("other.json skipped" in w for w in art["warnings"])


def test_pact_without_consumer_version_warns_staleness_unknown(checkout):
    assert any("no consumer version" in w and "unknown" in w for w in checkout["warnings"])


def test_request_body_fields_missing_from_manifest_are_warned():
    m = {
        "commit": "c1",
        "calls": [{"method": "POST", "path": "/users", "successStatus": "201", "inputs": {"body": [{"name": "name"}]}}],
    }
    ix = {
        "pact": "p.json",
        "description": "create",
        "providerStates": [],
        "method": "POST",
        "path": "/users",
        "query": {},
        "headers": {},
        "reqBody": {"name": "a", "admins": [1]},
        "status": 201,
        "respBody": None,
    }
    art = cc.build_artifact(m, [ix])
    assert any("admins" in w and "does not list" in w for w in art["warnings"])
    assert not any("'name'" in w for w in art["warnings"])


def test_fetch_only_saves_pact_and_lists_tests_keys(tmp_path, monkeypatch, capsys):
    pact = {
        "consumer": {"name": "c"},
        "provider": {"name": "p"},
        "interactions": [
            {
                "description": "get",
                "providerStates": [{"name": "a"}],
                "request": {"method": "GET", "path": "/x"},
                "response": {"status": 200},
            },
            {
                "description": "get",
                "providerStates": [{"name": "b"}],
                "request": {"method": "GET", "path": "/x"},
                "response": {"status": 404},
            },
            {"description": "once", "request": {"method": "GET", "path": "/y"}, "response": {"status": 200}},
        ],
    }
    monkeypatch.setattr(
        cc,
        "fetch_broker_pact",
        lambda *a, **k: cc._interactions_from_pact(pact, "c-p.json")[0:1] + ({"name": "c-p.json"},),
    )
    rc = cc.main(
        [
            "--fetch-only",
            "--broker-url",
            "https://b",
            "--save-pacts",
            str(tmp_path),
            "--consumer",
            "c",
            "--provider",
            "p",
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert list(out["tests"]) == ["get#a", "get#b", "once"]


def test_fetch_only_needs_its_flags(capsys):
    assert cc.main(["--fetch-only"]) == 0
    assert "--fetch-only needs" in capsys.readouterr().err


def test_no_pacts_wins_over_pacts_and_says_so(tmp_path, capsys):
    pact = _write_pact(tmp_path, "mine.json")
    out = tmp_path / "a.json"
    cc.main(["--manifest", _manifest_file(tmp_path), "--no-pacts", "--pacts", pact, "--out", str(out), "--quiet"])
    art = json.loads(out.read_text())
    assert "pacts" not in art["source"]
    assert "pacts are ignored" in capsys.readouterr().err
    assert any("pacts are ignored" in w for w in art["warnings"])


def test_summary_shows_warning_text_observation_kinds_and_input_response(checkout):
    text = cc.format_summary(checkout)
    assert "Input -> response:" in text
    assert "no consumer version" in text  # warning text, not just a count
    obs = len(checkout["observations"])
    assert f"Observations: {obs}" in text


def test_summary_hint_when_every_listed_operation_has_a_pact(checkout):
    ops = checkout["totals"]["operations"]
    assert ops["asserted"] == ops["total"]
    assert "confirm the manifest lists every call" in cc.format_summary(checkout)
    art = json.loads(json.dumps(checkout))
    art["totals"]["operations"]["asserted"] -= 1
    art["totals"]["operations"]["declared"] += 1
    assert "Every operation listed has a pact" not in cc.format_summary(art)


def test_summary_na_message_depends_on_deliberate_reads():
    m = {"commit": "c1", "calls": [{"method": "GET", "path": "/a", "successStatus": "200", "readsNothing": True}]}
    art = cc.build_artifact(m, [])
    assert "no reads are expected" in cc.format_summary(art, True)
    assert "a gap in discovery" in cc.format_summary(art, False)


def test_summary_warnings_are_not_truncated(checkout):
    art = json.loads(json.dumps(checkout))
    art["warnings"] = ["x" * 300]
    assert "x" * 300 in cc.format_summary(art)


def test_saved_broker_pact_keeps_broker_origin(tmp_path):
    pact = {
        "consumer": {"name": "c"},
        "provider": {"name": "p"},
        "_links": {"pb:consumer-version": {"name": "abc1234"}},
        "interactions": [],
    }
    f = tmp_path / "c-p.json"
    f.write_text(json.dumps(pact))
    _, infos = cc.load_pacts([str(f)])
    assert infos[0]["from"] == "broker" and infos[0]["consumerVersion"] == "abc1234"


def test_plain_pact_file_stays_a_file(tmp_path):
    f = tmp_path / "c-p.json"
    f.write_text(json.dumps({"consumer": {"name": "c"}, "provider": {"name": "p"}, "interactions": []}))
    assert cc.load_pacts([str(f)])[1][0]["from"] == "file"


def test_hint_needs_two_operations():
    one = {"commit": "c1", "calls": [{"method": "GET", "path": "/a", "successStatus": "200"}]}
    ix = {
        "pact": "p",
        "description": "d",
        "providerStates": [],
        "method": "GET",
        "path": "/a",
        "query": {},
        "headers": {},
        "reqBody": None,
        "status": 200,
        "respBody": None,
    }
    art = cc.build_artifact(one, [ix])
    assert art["totals"]["operations"]["asserted"] == 1
    assert "Every operation listed" not in cc.format_summary(art)


def test_free_form_input_is_one_item_and_optional_adds_none():
    m = {
        "commit": "c1",
        "calls": [
            {
                "method": "POST",
                "path": "/u",
                "successStatus": "201",
                "inputs": {
                    "body": [
                        {"name": "name"},
                        {"name": "tag", "optional": True},
                        {"name": "seat", "values": ["A", "B"]},
                    ]
                },
            }
        ],
    }
    ids = [i["id"] for i in cc.build_artifact(m, [])["operations"][0]["items"] if i["level"] == "validInput"]
    assert sorted(ids) == [
        "POST /u#input:body:name",
        "POST /u#input:body:seat=A",
        "POST /u#input:body:seat=B",
        "POST /u#input:body:tag",
    ]


def test_warns_when_a_2xx_is_handled_but_success_status_is_unset():
    m = {"commit": "c1", "calls": [{"method": "POST", "path": "/a", "handledStatuses": ["202"]}]}
    assert any("pin successStatus" in w for w in cc.build_artifact(m, [])["warnings"])
    m["calls"][0]["successStatus"] = "200"
    assert not any("pin successStatus" in w for w in cc.build_artifact(m, [])["warnings"])


def test_body_warning_ignores_parents_of_listed_nested_fields_and_groups_per_operation():
    m = {
        "commit": "c1",
        "calls": [
            {
                "method": "POST",
                "path": "/o",
                "successStatus": "201",
                "inputs": {"body": [{"name": "members[].email"}]},
            }
        ],
    }

    def ix(n, extra):
        return {
            "pact": "p",
            "description": f"d{n}",
            "providerStates": [],
            "method": "POST",
            "path": "/o",
            "query": {},
            "headers": {},
            "reqBody": {"members": [{"email": "a"}], **extra},
            "status": 201,
            "respBody": None,
        }

    art = cc.build_artifact(m, [ix(1, {"admins": []}), ix(2, {"admins": [], "grant_type": "x"})])
    body_warnings = [w for w in art["warnings"] if "does not list" in w]
    assert len(body_warnings) == 1
    assert "admins" in body_warnings[0] and "grant_type" in body_warnings[0] and "members" not in body_warnings[0]


def _variant_manifests():
    call = {"method": "GET", "path": "/a/{id}", "callSite": {"file": "a.ts", "line": 1, "symbol": "A.b"}}
    yield (
        "no calls (message-only provider)",
        {"commit": "c1", "consumer": {"name": "c"}, "provider": {"name": "p"}, "calls": []},
    )
    yield (
        "202 with pinned 200",
        {"commit": "c1", "calls": [{**call, "successStatus": "200", "handledStatuses": ["202", "non-2XX"]}]},
    )
    yield "int statuses", {"commit": "c1", "calls": [{**call, "successStatus": 200, "handledStatuses": [404, 500]}]}
    yield (
        "unresolved call",
        {"commit": "c1", "calls": [{"unresolvedReason": "runtime url", "callSite": call["callSite"]}]},
    )
    yield (
        "reads and pass-through",
        {
            "commit": "c1",
            "calls": [
                {**call, "successStatus": "200", "responseFields": {"200": ["a.b", "[].x"]}, "passThrough": ["404"]}
            ],
        },
    )
    yield (
        "inputs and optional",
        {
            "commit": "c1",
            "calls": [
                {
                    **call,
                    "inputs": {
                        "parameters": [
                            {"name": "q", "in": "query", "values": ["a", "b"]},
                            {"name": "r", "in": "query", "optional": True},
                        ],
                        "body": [{"name": "x"}, {"name": "y[].z", "optional": True}],
                        "headers": [{"name": "x-k", "values": ["1", "2"]}],
                    },
                }
            ],
        },
    )


@pytest.mark.parametrize("name,manifest", list(_variant_manifests()), ids=lambda v: v if isinstance(v, str) else "")
def test_generated_artifacts_always_validate(name, manifest):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    ix = {
        "pact": "p.json",
        "description": "d",
        "providerStates": [],
        "method": "GET",
        "path": "/a/1",
        "query": {"q": ["a"]},
        "headers": {},
        "reqBody": {"x": 1},
        "status": 200,
        "respBody": {"a": {"b": 1}},
    }
    for interactions in ([], [ix]):
        art = cc.build_artifact(manifest, interactions)
        errors = list(jsonschema.Draft202012Validator(schema).iter_errors(art))
        assert not errors, f"{name}: {errors[0].message}"


def _pix(**kw):
    base = {
        "pact": "p.json",
        "description": "d",
        "providerStates": [],
        "method": "GET",
        "path": "/a",
        "query": {},
        "headers": {},
        "reqBody": None,
        "status": 200,
        "respBody": None,
    }
    return {**base, **kw}


@pytest.mark.parametrize("sent", ["fast", ["fast"], ["fast", "other"]], ids=["string", "list", "list of two"])
def test_header_value_matches_whether_the_pact_holds_a_string_or_a_list(sent):
    m = {
        "commit": "c1",
        "calls": [
            {
                "method": "GET",
                "path": "/a",
                "successStatus": "200",
                "inputs": {"headers": [{"name": "X-Speed", "values": ["fast", "slow"]}]},
            }
        ],
    }
    art = cc.build_artifact(m, [_pix(headers={"x-speed": sent})])
    ev = {i["id"]: i["provenance"]["evidence"] for i in art["operations"][0]["items"] if i["level"] == "validInput"}
    assert ev["GET /a#input:header:X-Speed=fast"] == "asserted"
    assert ev["GET /a#input:header:X-Speed=slow"] == "declared"


def test_exclude_statuses_applies_to_the_success_response_too():
    m = {"commit": "c1", "calls": [{"method": "GET", "path": "/a", "successStatus": "200", "handledStatuses": ["404"]}]}
    art = cc.build_artifact(m, [_pix()], exclude_statuses=["200"])
    items = {i["id"]: i["provenance"] for i in art["operations"][0]["items"] if i["level"] == "response"}
    assert items["GET /a#response:200"]["evidence"] == "waived"
    assert "excludeStatuses" in items["GET /a#response:200"]["waiver"]["reason"]
    assert art["totals"]["responses"]["waived"] == 1 and art["totals"]["responses"]["total"] == 2
    # not excluded: the success response is still measured
    art = cc.build_artifact(m, [_pix()])
    assert {i["provenance"]["evidence"] for i in art["operations"][0]["items"] if i["id"] == "GET /a#response:200"} == {
        "asserted"
    }


def test_optional_input_with_values_has_both_the_value_and_the_presence_axis():
    m = {
        "commit": "c1",
        "calls": [
            {
                "method": "GET",
                "path": "/a",
                "successStatus": "200",
                "inputs": {
                    "parameters": [
                        {"name": "filter", "in": "query", "values": ["a", "b"], "optional": True},
                        {"name": "sort", "in": "query", "values": ["x", "y"]},
                    ]
                },
            }
        ],
    }
    ixs = [_pix(query={"filter": ["a"], "sort": ["x"]}), _pix(description="e", query={"sort": ["y"]})]
    art = cc.build_artifact(m, ixs)
    op = art["operations"][0]
    pair = op["crossCoverage"]["fieldPairs"][0]
    assert pair["total"] == 6  # filter {a, b, absent} x sort {x, y}
    assert {tuple(c["values"]) for c in pair["covered"]} == {("a", "x"), ("absent", "y")}
    rows = op["suggestions"]["coveringArray"]["rows"]
    assert any(r["query:filter"] == "absent" for r in rows) or any(r["query:filter"] == "b" for r in rows)


def test_large_enum_limit_keeps_the_absent_value():
    assert cc._limit_axis(["1", "2", "3", "4", "5", "6", "absent"], 5)[-1] == "absent"
    assert cc._limit_axis(["a", "b"], 0) == []
