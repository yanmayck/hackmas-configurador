import json, unittest
from management import MANAGEMENT, provision, vault_refs, _VAULT
from tools import CATALOG, tool_provision

class Mock:
    def __init__(self, routes): self.routes=routes; self.calls=[]
    def __call__(self, method, path, payload=None):
        self.calls.append((method,path))
        for (m,prefix),resp in self.routes.items():
            if m==method and path.startswith(prefix): return resp
        return 404, {"error":"no mock"}

class ManagementTest(unittest.TestCase):
    def setUp(self): _VAULT.clear()
    def test_supabase_creates_project_keys_by_ref_only(self):
        mock=Mock({("GET","/organizations"):(200,[{"id":"org1"}]),
          ("POST","/projects"):(201,{"id":"ref123","status":"ACTIVE_HEALTHY"}),
          ("GET","/projects/ref123/api-keys"):(200,[
            {"name":"anon","api_key":"anon-secret-value"},
            {"name":"service_role","api_key":"svc-secret-value"}])})
        out=provision("supabase","create_project",{"name":"app"},transport=mock)
        self.assertEqual(out["status"],"executed")
        blob=json.dumps(out)
        self.assertNotIn("anon-secret-value",blob)
        self.assertNotIn("svc-secret-value",blob)
        refs={r["ref"] for r in out["env_refs"]}
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY",refs)
        self.assertTrue(all(r["fingerprint"] for r in out["env_refs"]))
    def test_catalog_is_management_first(self):
        for svc in ("supabase","fly","stripe","cloudflare","sentry",
                    "resend","vercel","neon","upstash","railway"):
            self.assertIn("management_api",CATALOG[svc],svc)
            self.assertTrue(CATALOG[svc]["creates_via_api"],svc)
            self.assertTrue(CATALOG[svc]["human_once"],svc)
        self.assertIn("Management",CATALOG["supabase"]["management_api"])
        self.assertIn("NOT the ready-made",CATALOG["supabase"]["needs_user_login"])
    def test_inngest_honest_no_management_api(self):
        out=provision("inngest","create_app",{})
        self.assertEqual(out["status"],"planned_not_executed")
    def test_provision_needs_approval(self):
        out=tool_provision("supabase","create_project",{"name":"x"},approved=False)
        self.assertEqual(out["status"],"denied")
    def test_stripe_webhook_secret_by_ref(self):
        mock=Mock({("POST","/products"):(200,{"id":"prod_1"}),
          ("POST","/prices"):(200,{"id":"price_1"}),
          ("POST","/webhook_endpoints"):(200,{"id":"we_1","secret":"whsec_value"})})
        out=provision("stripe","create_checkout_test",
                      {"name":"app","webhook_url":"https://x.dev/hook"},transport=mock)
        self.assertEqual(out["status"],"executed")
        self.assertNotIn("whsec_value",json.dumps(out))
    def test_fly_not_connected_names_access_step(self):
        out=provision("fly","create_app",{"name":"x"})
        if out["status"]=="planned_not_executed":
            self.assertIn("Allow all sprites",out["human_once"]+out["reason"])
if __name__=="__main__": unittest.main()
