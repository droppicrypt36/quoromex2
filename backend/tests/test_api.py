"""API behaviour, including database persistence and invalid requests."""

from __future__ import annotations

import uuid

import pytest

from quoromex.molecular.descriptors import backend_status

RDKIT = backend_status().available
needs_rdkit = pytest.mark.skipif(not RDKIT, reason="chemistry backend not installed")

BASELINE = {
    "model_id": "quorum.canonical",
    "initial_conditions": {"N": 0.01, "S": 0.0, "V": 0.0},
    "settings": {"duration": 24.0, "n_points": 121},
}


class TestSystem:
    def test_health_reports_components_honestly(self, api_client):
        body = api_client.get("/api/v1/health").json()
        assert body["status"] in {"ok", "degraded"}
        assert body["database"]["reachable"] is True
        assert body["engines"]["biosim"]["registered_models"] >= 6
        descriptors = body["engines"]["molecular"]["descriptor_backend"]
        assert descriptors["available"] is RDKIT
        if not RDKIT:
            assert descriptors["install_hint"]

    def test_health_warns_when_unauthenticated(self, api_client):
        auth = api_client.get("/api/v1/health").json()["authentication"]
        if not auth["enabled"]:
            assert "unauthenticated" in auth["warning"]

    def test_openapi_is_served(self, api_client):
        schema = api_client.get("/openapi.json").json()
        assert schema["info"]["title"] == "QUOROMEX 2.0"
        for path in (
            "/api/v1/biosim/simulations",
            "/api/v1/biosim/sensitivity",
            "/api/v1/molecules",
            "/api/v1/discovery/parameters/derive",
        ):
            assert path in schema["paths"]

    def test_dashboard_is_served(self, api_client):
        response = api_client.get("/")
        assert response.status_code == 200
        assert "QUOROMEX" in response.text

    def test_audit_trail_records_actions(self, api_client):
        api_client.post("/api/v1/biosim/simulations", json=BASELINE)
        events = api_client.get("/api/v1/audit?limit=20").json()
        assert events["count"] >= 1
        assert any(e["action"] == "biosim.simulation.run" for e in events["events"])


class TestBiosimEndpoints:
    def test_list_models(self, api_client):
        models = api_client.get("/api/v1/biosim/models").json()
        ids = {m["model_id"] for m in models}
        assert "quorum.canonical" in ids
        assert "quorum.quenched" in ids

    def test_describe_model_exposes_units(self, api_client):
        body = api_client.get("/api/v1/biosim/models/quorum.canonical").json()
        assert body["state_variables"] == ["N", "S", "V"]
        assert body["algebraic_quantities"] == ["R"]
        assert all(p["unit"] for p in body["parameters"])
        assert "final_V" in body["available_metrics"]

    def test_unknown_model_is_404(self, api_client):
        assert api_client.get("/api/v1/biosim/models/nope").status_code == 404

    def test_simulation_returns_and_persists(self, api_client):
        response = api_client.post("/api/v1/biosim/simulations", json={**BASELINE, "include_series": True})
        assert response.status_code == 201
        body = response.json()
        assert len(body["time"]) == 121
        assert set(body["states"]) == {"N", "S", "V"}
        assert body["quantitative_biological_claim_supported"] is False
        assert "describe" in body["interpretation_notice"] or "model" in body["interpretation_notice"]
        run_id = body["persisted_run_id"]
        assert run_id

        stored = api_client.get(f"/api/v1/biosim/results/{run_id}").json()
        assert stored["run_hash"] == body["run_hash"]
        assert {p["name"] for p in stored["parameters"]} == set(body["parameters"])
        for parameter in stored["parameters"]:
            assert parameter["unit"]
            assert parameter["evidence_level"]
        assert {r["variable"] for r in stored["results"]} == {"N", "S", "V", "R"}

    def test_persist_false_stores_nothing(self, api_client):
        before = api_client.get("/api/v1/biosim/results?limit=500").json()["count"]
        body = api_client.post(
            "/api/v1/biosim/simulations", json={**BASELINE, "persist": False}
        ).json()
        assert body["persisted_run_id"] is None
        after = api_client.get("/api/v1/biosim/results?limit=500").json()["count"]
        assert after == before

    def test_unknown_run_is_404(self, api_client):
        assert api_client.get(f"/api/v1/biosim/results/{uuid.uuid4()}").status_code == 404

    @pytest.mark.parametrize(
        "payload",
        [
            {**BASELINE, "initial_conditions": {"N": 0.01}},
            {**BASELINE, "initial_conditions": {"N": -1, "S": 0, "V": 0}},
            {**BASELINE, "parameters": {"unknown_param": 1.0}},
            {**BASELINE, "parameters": {"K": 0.0}},
            {**BASELINE, "settings": {"duration": 24, "n_points": 121, "method": "EULER"}},
        ],
    )
    def test_invalid_requests_are_422(self, api_client, payload):
        assert api_client.post("/api/v1/biosim/simulations", json=payload).status_code == 422

    def test_unknown_field_rejected(self, api_client):
        response = api_client.post(
            "/api/v1/biosim/simulations", json={**BASELINE, "surprise": 1}
        )
        assert response.status_code == 422

    def test_duration_ceiling_enforced(self, api_client):
        response = api_client.post(
            "/api/v1/biosim/simulations",
            json={**BASELINE, "settings": {"duration": 1e9, "n_points": 100}},
        )
        assert response.status_code == 422
        assert "maximum" in str(response.json()["detail"])

    def test_sensitivity_endpoint(self, api_client):
        body = api_client.post(
            "/api/v1/biosim/sensitivity",
            json={
                "model_id": "quorum.canonical",
                "initial_conditions": BASELINE["initial_conditions"],
                "metric": "final_V",
                "relative_step": 0.05,
                "settings": {"duration": 96.0, "n_points": 193},
            },
        ).json()
        assert body["metric"] == "final_V"
        assert body["entries"]
        assert "not a global sensitivity analysis" in body["notice"]
        beta = next(e for e in body["entries"] if e["parameter"] == "beta")
        assert beta["normalised_sensitivity"] > 0

    def test_sensitivity_rejects_unknown_metric(self, api_client):
        response = api_client.post(
            "/api/v1/biosim/sensitivity",
            json={
                "model_id": "quorum.canonical",
                "initial_conditions": BASELINE["initial_conditions"],
                "metric": "final_Q",
            },
        )
        assert response.status_code == 422

    def test_scenario_comparison(self, api_client):
        body = api_client.post(
            "/api/v1/biosim/scenarios/compare",
            json={
                "model_id": "quorum.quenched",
                "initial_conditions": BASELINE["initial_conditions"],
                "scenarios": [
                    {"name": "q50", "parameters": {"q": 0.5}},
                    {"name": "q90", "parameters": {"q": 0.9}},
                ],
                "settings": {"duration": 96.0, "n_points": 193},
            },
        ).json()
        table = body["metric_table"]
        assert table["q90"]["final_V"] < table["q50"]["final_V"] < table["baseline"]["final_V"]
        assert body["relative_to_baseline"]["q50"]["final_V"] == pytest.approx(-0.5, rel=1e-2)

    def test_scenario_limit_enforced(self, api_client):
        response = api_client.post(
            "/api/v1/biosim/scenarios/compare",
            json={
                "model_id": "quorum.quenched",
                "initial_conditions": BASELINE["initial_conditions"],
                "scenarios": [{"name": f"s{i}", "parameters": {"q": 0.1}} for i in range(25)],
            },
        )
        assert response.status_code == 422

    def test_csv_export_has_metadata_header(self, api_client):
        response = api_client.post("/api/v1/biosim/simulations/export.csv", json=BASELINE)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert "attachment" in response.headers["content-disposition"]
        assert "# run_hash:" in response.text
        assert "time_h,N,S,V,R" in response.text


class TestMolecularEndpoints:
    def test_backend_status_endpoint(self, api_client):
        body = api_client.get("/api/v1/molecular/analytics/backend").json()
        assert body["descriptors"]["available"] is RDKIT
        assert body["interaction_engines"][0]["implemented"] is False

    def test_compound_requires_a_source(self, api_client):
        response = api_client.post(
            "/api/v1/molecules",
            json={"name": "x", "smiles": "CCO", "provenance": {"source": ""}},
        )
        assert response.status_code == 422

    @needs_rdkit
    def test_create_compound_computes_and_stores_descriptors(self, api_client):
        body = api_client.post(
            "/api/v1/molecules",
            json={
                "name": "4-hydroxy-2,5-dimethyl-3(2H)-furanone",
                "smiles": "CC1OC(=O)C(O)=C1C",
                "chemical_class": "furanone",
                "origin": "natural_product",
                "provenance": {
                    "evidence_level": "literature_reported",
                    "source": "unit test fixture",
                },
            },
        )
        assert body.status_code == 201
        payload = body.json()
        assert payload["properties"]["backend"] == "rdkit"
        assert payload["properties"]["evidence_level"] == "predicted"
        assert payload["compound"]["inchikey"]
        assert payload["compound"]["molecular_weight"] > 0

        detail = api_client.get(f"/api/v1/molecules/{payload['compound']['id']}").json()
        assert detail["properties"][0]["units"]["molecular_weight"] == "g/mol"

    @needs_rdkit
    def test_invalid_smiles_rejected_on_creation(self, api_client):
        response = api_client.post(
            "/api/v1/molecules",
            json={
                "name": "broken",
                "smiles": "C1CC",
                "provenance": {"source": "unit test"},
            },
        )
        assert response.status_code == 422

    @needs_rdkit
    def test_adhoc_descriptors(self, api_client):
        body = api_client.post(
            "/api/v1/molecular/analytics/descriptors", json={"smiles": "CCO"}
        ).json()
        assert body["properties"]["molecular_weight"] == pytest.approx(46.07, abs=0.05)
        assert body["canonical_smiles"] == "CCO"
        assert "not a prediction of activity" in body["lipinski"]["interpretation"]

    @needs_rdkit
    def test_similarity_search(self, api_client):
        api_client.post(
            "/api/v1/molecules",
            json={
                "name": "propan-1-ol",
                "smiles": "CCCO",
                "provenance": {"source": "unit test"},
            },
        )
        body = api_client.post(
            "/api/v1/molecular/analytics/similarity",
            json={"query_smiles": "CCCO", "threshold": 0.3},
        ).json()
        assert body["hits"]
        assert body["hits"][0]["similarity"] == pytest.approx(1.0)
        assert "not evidence of shared activity" in body["interpretation"]

    def test_protein_round_trip(self, api_client):
        created = api_client.post(
            "/api/v1/proteins",
            json={
                "name": "Test regulator",
                "organism": "Pseudomonas aeruginosa",
                "sequence": "MKTLRVQDE",
                "accession": "TEST001",
                "provenance": {"evidence_level": "literature_reported", "source": "unit test"},
            },
        )
        assert created.status_code == 201
        assert created.json()["sequence_length"] == 9
        listing = api_client.get("/api/v1/proteins").json()
        assert any(p["accession"] == "TEST001" for p in listing["proteins"])

    def test_protein_rejects_invalid_sequence(self, api_client):
        response = api_client.post(
            "/api/v1/proteins",
            json={
                "name": "bad",
                "organism": "x",
                "sequence": "MKT123!!",
                "provenance": {"source": "unit test"},
            },
        )
        assert response.status_code == 422

    def test_candidate_scoring_and_listing(self, api_client):
        compound = api_client.post(
            "/api/v1/molecules",
            json={
                "name": "candidate compound",
                "smiles": "CCOC(=O)C",
                "provenance": {"source": "unit test"},
            },
        ).json()["compound"]

        created = api_client.post(
            "/api/v1/molecular/candidates",
            json={
                "compound_id": compound["id"],
                "evidence": [
                    {
                        "statement": "reduces modelled response",
                        "evidence_level": "predicted",
                        "source": "biosim exploratory run",
                    }
                ],
                "safety": "not_assessed",
            },
        )
        assert created.status_code == 201
        body = created.json()
        assert 0 <= body["priority"]["score"] <= 1
        assert "Not a prediction of efficacy" in body["priority"]["interpretation"]

        listing = api_client.get("/api/v1/molecular/candidates").json()
        assert listing["count"] >= 1
        assert "not a ranking of predicted efficacy" in listing["interpretation"].lower()

    def test_candidate_for_unknown_compound_is_404(self, api_client):
        response = api_client.post(
            "/api/v1/molecular/candidates", json={"compound_id": str(uuid.uuid4())}
        )
        assert response.status_code == 404


class TestDiscoveryEndpoints:
    def test_gate_refuses_promoted_prediction(self, api_client):
        response = api_client.post(
            "/api/v1/discovery/parameters/derive",
            json={
                "model_id": "quorum.canonical",
                "parameter_name": "Ks",
                "value": 0.9,
                "source_evidence": "calibrated",
                "source_description": "docking score",
            },
        )
        assert response.status_code == 409
        assert "CalibrationRecord" in response.json()["detail"]

    def test_gate_accepts_prediction_as_exploratory(self, api_client):
        body = api_client.post(
            "/api/v1/discovery/parameters/derive",
            json={
                "model_id": "quorum.canonical",
                "parameter_name": "Ks",
                "value": 0.9,
                "source_evidence": "predicted",
                "source_description": "docking score for LasR",
            },
        ).json()
        assert body["exploratory"] is True
        assert body["parameter"]["unit"] == "a.u."

    def test_gate_accepts_documented_calibration(self, api_client):
        body = api_client.post(
            "/api/v1/discovery/parameters/derive",
            json={
                "model_id": "quorum.canonical",
                "parameter_name": "Ks",
                "value": 0.9,
                "source_evidence": "calibrated",
                "source_description": "independent dose-response fit",
                "calibration": {
                    "parameter_name": "Ks",
                    "value": 0.9,
                    "unit": "a.u.",
                    "dataset_identifier": "dose-response 2026-03",
                    "measurement_description": "reporter fluorescence vs signal",
                    "procedure": "least-squares Hill fit",
                    "uncertainty": 0.05,
                    "uncertainty_kind": "standard error",
                },
            },
        )
        assert body.status_code == 200
        payload = body.json()
        assert payload["exploratory"] is False
        assert payload["parameter"]["provenance"]["evidence_level"] == "calibrated"

    def test_gate_rejects_unknown_parameter(self, api_client):
        response = api_client.post(
            "/api/v1/discovery/parameters/derive",
            json={
                "model_id": "quorum.canonical",
                "parameter_name": "not_a_parameter",
                "value": 1.0,
                "source_evidence": "predicted",
                "source_description": "x",
            },
        )
        assert response.status_code == 422

    def test_claim_check(self, api_client):
        predicted = api_client.get(
            "/api/v1/discovery/claim-check?evidence_level=predicted"
        ).json()
        assert predicted["quantitative_biological_claim_permitted"] is False
        calibrated = api_client.get(
            "/api/v1/discovery/claim-check?evidence_level=calibrated"
        ).json()
        assert calibrated["quantitative_biological_claim_permitted"] is True

    def test_hypothesis_without_test_gets_a_warning(self, api_client):
        body = api_client.post(
            "/api/v1/discovery/hypotheses",
            json={"title": "Untestable", "statement": "Something happens."},
        ).json()
        assert body["is_falsifiable"] is False
        assert "not yet usable research" in body["warning"]

    def test_hypothesis_with_test_is_clean(self, api_client):
        body = api_client.post(
            "/api/v1/discovery/hypotheses",
            json={
                "title": "Quenching lowers response",
                "statement": "A quencher of efficacy q lowers steady-state V proportionally.",
                "proposed_experimental_test": "Reporter dose-response against vehicle control.",
            },
        ).json()
        assert body["is_falsifiable"] is True
        assert "warning" not in body

    def test_report_assembles_from_recorded_runs(self, api_client):
        run_id = api_client.post("/api/v1/biosim/simulations", json=BASELINE).json()[
            "persisted_run_id"
        ]
        hypothesis_id = api_client.post(
            "/api/v1/discovery/hypotheses",
            json={
                "title": "Reported hypothesis",
                "statement": "s",
                "proposed_experimental_test": "t",
            },
        ).json()["id"]

        report = api_client.post(
            "/api/v1/discovery/reports",
            json={
                "title": "Exploratory report",
                "hypothesis_id": hypothesis_id,
                "simulation_run_ids": [run_id],
            },
        )
        assert report.status_code == 201
        body = report.json()
        assert body["evidential_standing"]["quantitative_biological_claim_permitted"] is False
        assert body["simulations"][0]["run_id"] == run_id
        assert body["simulations"][0]["parameters"]
        assert "conclusion" not in body
        assert body["limitations"]

    def test_report_with_unknown_run_is_404(self, api_client):
        response = api_client.post(
            "/api/v1/discovery/reports",
            json={"title": "t", "simulation_run_ids": [str(uuid.uuid4())]},
        )
        assert response.status_code == 404


class TestAuthentication:
    def test_api_key_is_enforced_when_configured(self, monkeypatch):
        from fastapi.testclient import TestClient

        from quoromex.config import Settings, get_settings
        from quoromex.main import create_app

        get_settings.cache_clear()
        monkeypatch.setenv("QUOROMEX_API_KEY", "secret-key")
        try:
            with TestClient(create_app()) as client:
                assert client.get("/api/v1/biosim/models").status_code == 401
                ok = client.get(
                    "/api/v1/biosim/models", headers={"X-API-Key": "secret-key"}
                )
                assert ok.status_code == 200
                wrong = client.get(
                    "/api/v1/biosim/models", headers={"X-API-Key": "nope"}
                )
                assert wrong.status_code == 401
                # Health stays reachable so an orchestrator can probe it.
                assert client.get("/api/v1/health").status_code == 200
        finally:
            monkeypatch.delenv("QUOROMEX_API_KEY", raising=False)
            get_settings.cache_clear()
            assert Settings().api_key is None
