import unittest

from smoke_test.scope_inventory import build_scope


class ScopeInventoryTests(unittest.TestCase):
    def test_extracts_pages_routes_controls_forms_overlays_and_breakpoints(self):
        files = [
            {"path": "index.html", "content": """<nav><button aria-label="Open menu" aria-expanded="false">Menu</button><a href="/contact.html">Contact</a></nav><form id="contact"><input name="email" type="email" required><button type="submit">Send</button></form><div role="dialog" aria-modal="true" aria-label="Contact form"></div>"""},
            {"path": "contact.html", "content": "<main><h1>Contact</h1><button type='button'>Close</button></main>"},
            {"path": "styles.css", "content": "@media (max-width: 768px) { .nav { display:none } } @media (min-width: 40rem) { main{} }"},
            {"path": "app.js", "content": "menu.addEventListener('click', toggleMenu); form.addEventListener('submit', validate); history.pushState({}, '', '/contact');"},
            {"path": "App.tsx", "content": "<Route path=\"/settings\" element={<Settings/>}/><button onClick={openDialog}>Settings</button>"}
        ]
        scope = build_scope(files)
        self.assertEqual(scope["page_count"], 2)
        self.assertGreaterEqual(scope["control_count"], 3)
        self.assertEqual(scope["form_count"], 1)
        self.assertEqual(scope["overlays"][0]["label"], "Contact form")
        self.assertIn("/contact.html", scope["internal_routes"])
        self.assertIn("/settings", scope["internal_routes"])
        self.assertEqual(scope["component_file_count"], 1)
        self.assertEqual(scope["responsive_breakpoints"], ["40rem", "768px"])
        self.assertIn("menu_state", scope["script_feature_signals"])
        self.assertIn("navigation", scope["script_feature_signals"])

    def test_empty_source_returns_empty_scope_without_errors(self):
        scope = build_scope([])
        self.assertEqual(scope["page_count"], 0)
        self.assertEqual(scope["control_count"], 0)
        self.assertEqual(scope["internal_routes"], [])


if __name__ == "__main__":
    unittest.main()
