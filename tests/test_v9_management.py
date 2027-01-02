"""Management-API executors vs official payload shapes (audited
2027-01-02). Mocks are faithful to each provider's documented
request/response shape; no real credential anywhere -- values like
"sb_publishable_fake" are synthetic markers that must never appear
in a returned result (vault refs + fingerprints only)."""
import json
import unittest

from management import MANAGEMENT, provision, vault_put, _VAULT
from tools import CATALOG, tool_provision

FAST = {"_poll_interval_s": 0, "_poll_attempts": 3}


class Mock:
    """routes: {(method, path_prefix): (status, body)} or a list of
    such tuples consumed in order (for polling)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, method, path, payload=None, form=False,
                 headers=None):
        self.calls.append({"method": method, "path": path,
                           "payload": payload, "form": form,
                           "headers": headers or {}})
        for (m, prefix), resp in sorted(
                self.routes.items(),
                key=lambda kv: -len(kv[0][1])):
            if m == method and path.startswith(prefix):
                if isinstance(resp, list):
                    return resp.pop(0) if len(resp) > 1 else resp[0]
                return resp
        return 404, {"error": "no mock"}

    def payloads(self, method, prefix):
        return [c["payload"] for c in self.calls
                if c["method"] == method
                and c["path"].startswith(prefix)]


class ManagementTest(unittest.TestCase):
    def setUp(self):
        _VAULT.clear()

    # --- Supabase -------------------------------------------------
    def _supabase_mock(self, keys, health=None):
        return Mock({
            ("GET", "/organizations"): (200, [
                {"id": "org-uuid", "slug": "org-slug-1",
                 "name": "Org"}]),
            ("POST", "/projects"): (201, {
                "id": "deprecatedid", "ref": "abcdefghijklmnopqrst",
                "organization_slug": "org-slug-1",
                "status": "COMING_UP"}),
            ("GET", "/projects/abcdefghijklmnopqrst/health"):
                health or (200, [
                    {"name": "db", "status": "ACTIVE_HEALTHY"},
                    {"name": "auth", "status": "ACTIVE_HEALTHY"}]),
            ("GET", "/projects/abcdefghijklmnopqrst/api-keys"):
                (200, keys),
            ("POST", "/projects/abcdefghijklmnopqrst/api-keys"):
                (201, {"type": "publishable",
                       "api_key": "sb_publishable_created"}),
        })

    def test_supabase_org_slug_region_selection_publishable_secret(self):
        mock = self._supabase_mock([
            {"name": "anon", "type": "legacy",
             "api_key": "legacy-anon-value"},
            {"name": "publishable", "type": "publishable",
             "api_key": "sb_publishable_fake"},
            {"name": "secret", "type": "secret",
             "api_key": "sb_secret_fake"}])
        out = provision("supabase", "create_project",
                        {"name": "app", **FAST}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertEqual(out["project_ref"],
                         "abcdefghijklmnopqrst")  # ref, not id
        payload = mock.payloads("POST", "/projects")[0]
        self.assertEqual(payload["organization_slug"], "org-slug-1")
        self.assertEqual(payload["region_selection"],
                         {"type": "specific", "code": "sa-east-1"})
        for deprecated in ("organization_id", "region", "plan"):
            self.assertNotIn(deprecated, payload)
        self.assertTrue(payload["db_pass"])
        blob = json.dumps(out)
        for secret in ("sb_publishable_fake", "sb_secret_fake",
                       payload["db_pass"], "postgresql://"):
            self.assertNotIn(secret, blob)
        refs = {r["ref"] for r in out["env_refs"]}
        self.assertTrue({"SUPABASE_PUBLISHABLE_KEY",
                         "SUPABASE_SECRET_KEY", "SUPABASE_ANON_KEY",
                         "SUPABASE_SERVICE_ROLE_KEY",
                         "SUPABASE_DB_PASSWORD", "DATABASE_URL",
                         "SUPABASE_URL"} <= refs)
        self.assertIn("db.abcdefghijklmnopqrst.supabase.co",
                      _VAULT["DATABASE_URL"])
        self.assertEqual(_VAULT["SUPABASE_PUBLISHABLE_KEY"],
                         "sb_publishable_fake")

    def test_supabase_legacy_keys_fallback_and_post_api_keys(self):
        # Only legacy anon present: secret must be created via POST.
        mock = self._supabase_mock([
            {"name": "anon", "api_key": "legacy-anon-value"}])
        mock.routes[("POST",
                     "/projects/abcdefghijklmnopqrst/api-keys")] = \
            (201, {"type": "secret", "api_key": "sb_secret_created"})
        out = provision("supabase", "create_project",
                        {"name": "app", **FAST}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        posts = mock.payloads(
            "POST", "/projects/abcdefghijklmnopqrst/api-keys")
        self.assertEqual(posts, [{"type": "secret"}])
        self.assertEqual(_VAULT["SUPABASE_ANON_KEY"],
                         "legacy-anon-value")
        self.assertEqual(_VAULT["SUPABASE_SECRET_KEY"],
                         "sb_secret_created")

    def test_supabase_missing_keys_fails_loud(self):
        mock = self._supabase_mock([])
        mock.routes[("POST",
                     "/projects/abcdefghijklmnopqrst/api-keys")] = \
            (403, {"message": "insufficient scope"})
        out = provision("supabase", "create_project",
                        {"name": "app", **FAST}, transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("failing loud", out["error"])

    def test_supabase_unhealthy_poll_limit_fails_loud(self):
        mock = self._supabase_mock(
            [], health=(200, [{"name": "db",
                               "status": "COMING_UP"}]))
        out = provision("supabase", "create_project",
                        {"name": "app", **FAST}, transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("ACTIVE_HEALTHY", out["error"])
        health_calls = [c for c in mock.calls
                        if c["path"].endswith("/health")]
        self.assertEqual(len(health_calls), 3)

    def test_supabase_no_org_slug_fails(self):
        mock = Mock({("GET", "/organizations"): (200, [])})
        out = provision("supabase", "create_project",
                        {"name": "app"}, transport=mock)
        self.assertEqual(out["status"], "error")

    def test_supabase_apply_migration_schema_rls(self):
        mock = Mock({("POST", "/projects/ref123/database/migrations"):
                     (201, {"message": "ok"})})
        out = provision("supabase", "apply_migration", {
            "project_ref": "ref123", "migration_name": "init",
            "schema_sql": "create table t (id int);",
            "rls_sql": "alter table t enable row level security;"},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/projects/")[0]
        self.assertEqual(payload["name"], "init")
        self.assertIn("row level security", payload["query"])

    # --- Stripe ---------------------------------------------------
    def _stripe_mock(self, product=None, hook=None):
        return Mock({
            ("POST", "/products"): (200, product or
                                    {"id": "prod_1",
                                     "livemode": False}),
            ("POST", "/prices"): (200, {"id": "price_1",
                                        "livemode": False}),
            ("POST", "/webhook_endpoints"): hook or
                (200, {"id": "we_1", "livemode": False,
                       "secret": "whsec_fake_value"}),
        })

    def test_stripe_test_mode_idempotency_events_secret_by_ref(self):
        mock = self._stripe_mock()
        out = provision("stripe", "create_checkout_test", {
            "name": "app", "webhook_url": "https://x.dev/hook",
            "events": ["checkout.session.completed",
                       "invoice.paid"]}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertNotIn("whsec_fake_value", json.dumps(out))
        for call in mock.calls:
            self.assertTrue(call["form"])
            self.assertIn("Idempotency-Key", call["headers"])
        keys = [c["headers"]["Idempotency-Key"] for c in mock.calls]
        self.assertEqual(len(set(keys)), 3)
        hook_payload = mock.payloads("POST", "/webhook_endpoints")[0]
        self.assertEqual(hook_payload["enabled_events[]"],
                         ["checkout.session.completed",
                          "invoice.paid"])

    def test_stripe_live_mode_aborts(self):
        mock = self._stripe_mock(product={"id": "prod_live",
                                          "livemode": True})
        out = provision("stripe", "create_checkout_test",
                        {"name": "app"}, transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("livemode=true", out["error"])
        self.assertEqual(len(mock.calls), 1)  # aborted immediately

    def test_stripe_webhook_error_propagates_detailed(self):
        mock = self._stripe_mock(hook=(400, {"error": {
            "type": "invalid_request_error", "code": "url_invalid",
            "param": "url", "message": "Not a valid URL"}}))
        out = provision("stripe", "create_checkout_test", {
            "name": "app", "webhook_url": "notaurl"},
            transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("url_invalid", out["error"])
        self.assertEqual(out["product_id"], "prod_1")

    # --- Fly ------------------------------------------------------
    def test_fly_create_app_no_fabricated_url(self):
        mock = Mock({("POST", "/v1/apps"): (201, {"name": "myapp"})})
        out = provision("fly", "create_app",
                        {"name": "myapp", "org_slug": "my-org"},
                        transport=mock)
        self.assertEqual(out["status"], "executed")
        self.assertNotIn("url", out)
        self.assertFalse(out["online"])

    def test_fly_secrets_values_payload_version_only(self):
        vault_put("DATABASE_URL", "postgresql://u:p@host/db")
        mock = Mock({("POST", "/v1/apps/myapp/secrets"):
                     (200, {"version": "v42"})})
        out = provision("fly", "set_secrets_from_refs",
                        {"name": "myapp", "refs": ["DATABASE_URL"]},
                        transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/v1/apps/")[0]
        self.assertEqual(list(payload), ["values"])
        self.assertEqual(payload["values"]["DATABASE_URL"],
                         "postgresql://u:p@host/db")
        self.assertEqual(out["secret_version"], "v42")
        self.assertNotIn("postgresql://", json.dumps(out))

    def test_fly_create_machine_config_and_ip_url(self):
        vault_put("DATABASE_URL", "postgresql://u:p@host/db")
        mock = Mock({
            ("POST", "/v1/apps/myapp/machines"): (201, {
                "id": "m123", "state": "created",
                "region": "gru", "private_ip": "fdaa::1"}),
            ("POST", "/v1/apps/myapp/ip_assignments"): (201, {
                "ip": "203.0.113.7", "type": "shared_v4"}),
        })
        out = provision("fly", "create_machine", {
            "name": "myapp", "image": "registry.fly.io/myapp:v1",
            "region": "gru", "internal_port": 8000,
            "env_refs": ["DATABASE_URL"],
            "ip_assignments": ["shared_v4"]}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/v1/apps/myapp/machines")[0]
        self.assertEqual(payload["config"]["image"],
                         "registry.fly.io/myapp:v1")
        self.assertEqual(payload["config"]["services"][0]
                         ["internal_port"], 8000)
        self.assertIn("DATABASE_URL", payload["config"]["env"])
        self.assertNotIn("postgresql://", json.dumps(out))
        self.assertEqual(out["url"], "https://myapp.fly.dev")

    def test_fly_machine_without_ip_no_url(self):
        mock = Mock({("POST", "/v1/apps/myapp/machines"):
                     (201, {"id": "m1", "state": "created"})})
        out = provision("fly", "create_machine",
                        {"name": "myapp", "image": "img:1"},
                        transport=mock)
        self.assertEqual(out["status"], "executed")
        self.assertNotIn("url", out)
        self.assertFalse(out["online"])

    # --- Cloudflare -----------------------------------------------
    def test_cloudflare_validates_and_checks_success(self):
        mock = Mock({("POST", "/zones/zone1/dns_records"):
                     (200, {"success": True,
                            "result": {"id": "rec1"}})})
        out = provision("cloudflare", "create_dns_record", {
            "zone_id": "zone1", "record_name": "app.example.com",
            "type": "CNAME", "record_content": "myapp.fly.dev",
            "proxied": True, "ttl": 300}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/zones/")[0]
        self.assertEqual(payload["ttl"], 1)  # proxied => auto
        self.assertTrue(payload["proxied"])
        # Short name / empty content rejected before any call.
        for bad in ({"record_name": "app",
                     "record_content": "myapp.fly.dev"},
                    {"record_name": "app.example.com",
                     "record_content": ""}):
            out = provision("cloudflare", "create_dns_record",
                            {"zone_id": "zone1", **bad},
                            transport=Mock({}))
            self.assertEqual(out["status"], "error", bad)
        # TXT: no proxied field; success=false is an error.
        mock = Mock({("POST", "/zones/zone1/dns_records"):
                     (200, {"success": False, "errors": [
                         {"code": 81057,
                          "message": "Record already exists"}]})})
        out = provision("cloudflare", "create_dns_record", {
            "zone_id": "zone1", "record_name": "example.com",
            "type": "TXT", "record_content": "v=spf1 -all",
            "ttl": 3600}, transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("81057", out["error"])
        self.assertNotIn("proxied",
                         mock.payloads("POST", "/zones/")[0])

    # --- Sentry ---------------------------------------------------
    def test_sentry_team_slug_required_active_dsn_only(self):
        out = provision("sentry", "create_project",
                        {"name": "app", "org_slug": "org"},
                        transport=Mock({}))
        self.assertEqual(out["status"], "error")
        self.assertIn("team_slug", out["step"])
        mock = Mock({
            ("POST", "/teams/org/team1/projects/"):
                (201, {"slug": "app"}),
            ("GET", "/projects/org/app/keys/"): (200, [
                {"isActive": False,
                 "dsn": {"public": "https://old@sentry.io/1"}},
                {"isActive": True,
                 "dsn": {"public": "https://new@sentry.io/1"}}]),
        })
        out = provision("sentry", "create_project", {
            "name": "app", "org_slug": "org", "team_slug": "team1"},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertEqual(_VAULT["SENTRY_DSN"],
                         "https://new@sentry.io/1")
        self.assertNotIn("https://new@sentry.io/1",
                         json.dumps(out))

    def test_sentry_no_dsn_fails_loud(self):
        mock = Mock({
            ("POST", "/teams/org/team1/projects/"):
                (201, {"slug": "app"}),
            ("GET", "/projects/org/app/keys/"): (200, []),
        })
        out = provision("sentry", "create_project", {
            "name": "app", "org_slug": "org", "team_slug": "team1"},
            transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("SENTRY_DSN", out["error"])

    # --- Resend ---------------------------------------------------
    def test_resend_domain_region_verify_and_restricted_key(self):
        mock = Mock({
            ("POST", "/domains"): (201, {
                "id": "dom1", "status": "pending",
                "region": "sa-east-1", "records": []}),
            ("POST", "/domains/dom1/verify"):
                (200, {"id": "dom1", "status": "pending"}),
            ("POST", "/api-keys"): (201, {
                "id": "key1", "token": "re_fake_token"}),
        })
        out = provision("resend", "create_domain",
                        {"name": "example.com",
                         "region": "sa-east-1"}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertEqual(mock.payloads("POST", "/domains")[0],
                         {"name": "example.com",
                          "region": "sa-east-1"})
        out = provision("resend", "verify_domain",
                        {"domain_id": "dom1"}, transport=mock)
        self.assertEqual(out["status"], "executed")
        out = provision("resend", "create_api_key",
                        {"name": "app", "domain_id": "dom1"},
                        transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertEqual(mock.payloads("POST", "/api-keys")[0],
                         {"name": "app",
                          "permission": "sending_access",
                          "domain_id": "dom1"})
        self.assertEqual(_VAULT["RESEND_API_KEY"], "re_fake_token")
        self.assertNotIn("re_fake_token", json.dumps(out))

    # --- Vercel ---------------------------------------------------
    def test_vercel_create_team_framework_git_env_refs(self):
        vault_put("DATABASE_URL", "postgresql://u:p@host/db")
        mock = Mock({("POST", "/v11/projects"):
                     (200, {"id": "prj_1", "name": "app"})})
        out = provision("vercel", "create_project", {
            "name": "app", "team_id": "team_1",
            "framework": "nextjs",
            "repo": "owner/repo",
            "env_refs": ["DATABASE_URL"]}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        call = mock.calls[0]
        self.assertEqual(call["path"], "/v11/projects?teamId=team_1")
        self.assertEqual(call["payload"]["framework"], "nextjs")
        self.assertEqual(call["payload"]["gitRepository"],
                         {"type": "github", "repo": "owner/repo"})
        env = call["payload"]["environmentVariables"][0]
        self.assertEqual(env["key"], "DATABASE_URL")
        self.assertEqual(env["type"], "encrypted")
        self.assertNotIn("postgresql://", json.dumps(out))

    def test_vercel_set_env_upsert_failed_checked(self):
        vault_put("DATABASE_URL", "postgresql://u:p@host/db")
        mock = Mock({("POST", "/v10/projects/prj_1/env"):
                     (200, {"created": [{"key": "DATABASE_URL"}],
                            "failed": []})})
        out = provision("vercel", "set_env", {
            "project_id": "prj_1", "env_refs": ["DATABASE_URL"]},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertIn("upsert=true", mock.calls[0]["path"])
        mock = Mock({("POST", "/v10/projects/prj_1/env"):
                     (200, {"created": [], "failed": [
                         {"key": "DATABASE_URL",
                          "error": {"message": "bad target"}}]})})
        out = provision("vercel", "set_env", {
            "project_id": "prj_1", "env_refs": ["DATABASE_URL"]},
            transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("DATABASE_URL", out["error"])

    def test_vercel_deploy_git_source_polling_and_honest_planned(self):
        out = provision("vercel", "deploy", {"name": "app"},
                        transport=Mock({}))
        self.assertEqual(out["status"], "planned_not_executed")
        self.assertIn("gitSource", out["reason"])
        mock = Mock({
            ("POST", "/v13/deployments"): (200, {
                "id": "dpl_1", "readyState": "BUILDING",
                "url": "app-abc.vercel.app"}),
            ("GET", "/v13/deployments/dpl_1"): [
                (200, {"id": "dpl_1", "readyState": "BUILDING"}),
                (200, {"id": "dpl_1", "readyState": "READY",
                       "url": "app-abc.vercel.app"})],
        })
        out = provision("vercel", "deploy", {
            "name": "app", "project_id": "prj_1",
            "git_source": {"type": "github", "repoId": 123,
                           "ref": "main"}, **FAST},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertEqual(out["url"], "https://app-abc.vercel.app")
        payload = mock.payloads("POST", "/v13/deployments")[0]
        self.assertEqual(payload["gitSource"]["repoId"], 123)

    # --- Neon -----------------------------------------------------
    def test_neon_org_region_pg_operations_uri(self):
        mock = Mock({
            ("POST", "/projects"): (201, {
                "project": {"id": "neon1",
                            "region_id": "aws-sa-east-1"},
                "connection_uris": [{
                    "connection_uri":
                        "postgresql://u:p@host/db"}],
                "operations": [{"id": "op1",
                                "action": "create_compute",
                                "status": "running"}]}),
            ("GET", "/projects/neon1/operations/op1"):
                (200, {"operation": {"id": "op1",
                                     "status": "finished"}}),
        })
        out = provision("neon", "create_project", {
            "name": "app", "org_id": "org1",
            "region_id": "aws-sa-east-1", "pg_version": 16,
            **FAST}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/projects")[0]["project"]
        self.assertEqual(payload, {"name": "app", "org_id": "org1",
                                   "region_id": "aws-sa-east-1",
                                   "pg_version": 16})
        self.assertNotIn("postgresql://", json.dumps(out))

    def test_neon_missing_uri_fails_loud(self):
        mock = Mock({("POST", "/projects"): (201, {
            "project": {"id": "neon1"}, "connection_uris": []})})
        out = provision("neon", "create_project", {"name": "app"},
                        transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("connection_uri", out["error"])

    # --- Upstash --------------------------------------------------
    def test_upstash_payload_and_slug_endpoint(self):
        mock = Mock({("POST", "/redis/database"): (200, {
            "database_id": "db1", "endpoint": "us1-fake-12345",
            "rest_token": "fake-rest-token"})})
        out = provision("upstash", "create_redis",
                        {"name": "app"}, transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/redis/database")[0]
        self.assertEqual(payload, {
            "database_name": "app", "platform": "aws",
            "primary_region": "sa-east-1", "plan": "free",
            "tls": True})
        self.assertEqual(_VAULT["UPSTASH_REDIS_REST_URL"],
                         "https://us1-fake-12345.upstash.io")
        self.assertNotIn("fake-rest-token", json.dumps(out))

    def test_upstash_missing_rest_token_fails_loud(self):
        mock = Mock({
            ("POST", "/redis/database"): (200, {
                "database_id": "db1",
                "endpoint": "x.upstash.io"}),
            ("GET", "/redis/database/db1"): (200, {
                "database_id": "db1",
                "endpoint": "x.upstash.io"}),
        })
        out = provision("upstash", "create_redis", {"name": "app"},
                        transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("read-only", out["error"])

    # --- Railway --------------------------------------------------
    def test_railway_graphql_variables_workspace_errors(self):
        mock = Mock({("POST", "/graphql/v2"): (200, {"data": {
            "projectCreate": {"id": "rw1", "name": "app"}}})})
        out = provision("railway", "create_project", {
            "name": 'app" } { evil', "workspace_id": "ws1"},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        payload = mock.payloads("POST", "/graphql/v2")[0]
        self.assertIn("$input", payload["query"])
        self.assertNotIn("evil", payload["query"])
        self.assertEqual(payload["variables"]["input"],
                         {"name": 'app" } { evil',
                          "workspaceId": "ws1"})
        mock = Mock({("POST", "/graphql/v2"): (200, {"errors": [
            {"message": "Workspace not found"}]})})
        out = provision("railway", "create_project",
                        {"name": "app"}, transport=mock)
        self.assertEqual(out["status"], "error")
        self.assertIn("Workspace not found", out["error"])

    def test_railway_service_and_env_ref(self):
        vault_put("DATABASE_URL", "postgresql://u:p@host/db")
        mock = Mock({("POST", "/graphql/v2"): [
            (200, {"data": {"serviceCreate": {"id": "svc1",
                                              "name": "app"}}}),
            (200, {"data": {"variableUpsert": True}})]})
        out = provision("railway", "create_service",
                        {"name": "app", "project_id": "rw1"},
                        transport=mock)
        self.assertEqual(out["status"], "executed", out)
        out = provision("railway", "set_env_ref", {
            "project_id": "rw1", "ref": "DATABASE_URL"},
            transport=mock)
        self.assertEqual(out["status"], "executed", out)
        self.assertNotIn("postgresql://", json.dumps(out))

    # --- Inngest / catalog / policy -------------------------------
    def test_inngest_honest_partial_management(self):
        out = provision("inngest", "create_app", {})
        self.assertEqual(out["status"], "planned_not_executed")
        text = out["reason"] + " ".join(out["partial_management"])
        self.assertIn("sync", text)
        self.assertIn("no public management API creates", text)
        self.assertEqual(MANAGEMENT["inngest"]["creates"], [])

    def test_gateway_contract_exact_bases_and_sources(self):
        expected = {
            "supabase": "https://api.supabase.com/v1",
            "fly": "https://api.machines.dev",  # no /v1
            "stripe": "https://api.stripe.com/v1",
            "cloudflare": "https://api.cloudflare.com/client/v4",
            "sentry": "https://sentry.io/api/0",
            "resend": "https://api.resend.com",
            "vercel": "https://api.vercel.com",
            "neon": "https://console.neon.tech/api/v2",
            "upstash": "https://api.upstash.com/v2",
            "railway": "https://backboard.railway.com",
        }
        for svc, base in expected.items():
            self.assertEqual(MANAGEMENT[svc]["gateway_base_url"],
                             base, svc)
            self.assertEqual(CATALOG[svc]["gateway_base_url"],
                             base, svc)
            self.assertTrue(
                MANAGEMENT[svc]["official_source"]
                .startswith("https://"), svc)
        self.assertIn("v1-create-a-project",
                      MANAGEMENT["supabase"]["official_source"])
        self.assertIn("full_access",
                      MANAGEMENT["resend"]["human_once"].lower()
                      .replace("-", "_"))
        self.assertIn("Basic", MANAGEMENT["upstash"]["human_once"])
        self.assertIn("read-only",
                      MANAGEMENT["upstash"]["human_once"])
        self.assertIn("WORKSPACE",
                      MANAGEMENT["railway"]["human_once"])
        self.assertIn("project:write",
                      MANAGEMENT["sentry"]["human_once"])

    def test_catalog_is_management_first(self):
        for svc in ("supabase", "fly", "stripe", "cloudflare",
                    "sentry", "resend", "vercel", "neon",
                    "upstash", "railway"):
            self.assertIn("management_api", CATALOG[svc], svc)
            self.assertTrue(CATALOG[svc]["creates_via_api"], svc)
            self.assertTrue(CATALOG[svc]["human_once"], svc)
        self.assertIn("Management",
                      CATALOG["supabase"]["management_api"])
        self.assertIn("NOT the ready-made",
                      CATALOG["supabase"]["needs_user_login"])

    def test_provision_needs_approval(self):
        out = tool_provision("supabase", "create_project",
                             {"name": "x"}, approved=False)
        self.assertEqual(out["status"], "denied")

    def test_fly_not_connected_names_access_step(self):
        out = provision("fly", "create_app", {"name": "x"})
        if out["status"] == "planned_not_executed":
            self.assertIn("Allow all sprites",
                          out["human_once"] + out["reason"])


if __name__ == "__main__":
    unittest.main()
