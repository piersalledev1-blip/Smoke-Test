"""Build a source-derived feature inventory before browser exploration."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.controls: list[dict[str, Any]] = []
        self.links: list[dict[str, str]] = []
        self.forms: list[dict[str, Any]] = []
        self.overlays: list[dict[str, str]] = []
        self._form: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "form":
            self._form = {"id": a.get("id") or a.get("name") or "form", "method": (a.get("method") or "get").upper(), "action": a.get("action") or "", "fields": []}
            self.forms.append(self._form)
        if tag in {"a", "area"} and a.get("href"):
            self.links.append({"label": a.get("aria-label") or a.get("title") or "", "href": a["href"], "kind": "navigation" if tag == "a" else "area"})
        role = a.get("role", "")
        is_control = tag in {"button", "input", "select", "textarea", "summary"} or role in {"button", "link", "menuitem", "tab", "switch", "checkbox", "radio"}
        if is_control:
            item = {"tag": tag, "type": a.get("type", ""), "role": role, "label": a.get("aria-label") or a.get("title") or a.get("placeholder") or a.get("name") or a.get("id") or "", "id": a.get("id", ""), "name": a.get("name", ""), "href": a.get("href", ""), "required": "required" in a, "disabled": "disabled" in a, "expanded": a.get("aria-expanded"), "controls": a.get("aria-controls")}
            self.controls.append(item)
            if self._form is not None and tag in {"input", "select", "textarea", "button"}:
                self._form["fields"].append(item)
        if role == "dialog" or a.get("aria-modal") == "true" or tag == "dialog":
            self.overlays.append({"tag": tag, "label": a.get("aria-label") or a.get("aria-labelledby") or a.get("id") or "dialog", "role": role or "dialog"})

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._form = None


def build_scope(files: list[dict[str, str]]) -> dict[str, Any]:
    pages: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    forms: list[dict[str, Any]] = []
    links: list[dict[str, str]] = []
    overlays: list[dict[str, str]] = []
    breakpoints: set[str] = set()
    route_literals: set[str] = set()
    js_features: set[str] = set()
    css_states: set[str] = set()
    component_files: list[str] = []
    source_routes: set[str] = set()

    for item in files:
        path, content = item.get("path", ""), item.get("content", "")
        ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
        is_markup = ext in {"html", "htm", "jsx", "tsx", "vue", "svelte"}
        is_script = ext in {"js", "mjs", "jsx", "ts", "tsx", "vue", "svelte"}
        if is_markup:
            parser = _PageParser()
            try:
                parser.feed(content)
            except Exception:
                pass
            if ext in {"html", "htm"}:
                pages.append({"path": path, "controls": len(parser.controls), "forms": len(parser.forms), "links": len(parser.links), "overlays": len(parser.overlays)})
            else:
                component_files.append(path)
            controls.extend({"page": path, **x} for x in parser.controls)
            forms.extend({"page": path, **x} for x in parser.forms)
            links.extend({"page": path, **x} for x in parser.links)
            overlays.extend({"page": path, **x} for x in parser.overlays)
            for route in re.findall(r"(?:href|to)\s*=\s*[\"'](/[^\"'#?]+)", content):
                route_literals.add(route)
        if ext == "css":
            for match in re.findall(r"@media\s*[^\{]*?(?:max-width|min-width)\s*:\s*([\d.]+\s*(?:px|em|rem|vw))", content, re.I):
                breakpoints.add(re.sub(r"\s+", "", match).lower())
            for state in (":hover", ":focus", ":focus-visible", ":active", ":disabled", ":checked"):
                if state in content:
                    css_states.add(state)
        if is_script:
            patterns = {
                "event_listeners": r"addEventListener\s*\(",
                "click_handlers": r"onClick|onclick|\.click\s*\(",
                "form_handlers": r"submit|FormData|requestSubmit",
                "navigation": r"location\.(?:href|assign|replace)|history\.(?:pushState|replaceState)|router\.(?:push|navigate)|createBrowserRouter|<Route",
                "overlay_state": r"dialog|modal|drawer|popover|aria-expanded|aria-hidden",
                "menu_state": r"hamburger|mobile.?menu|menuToggle|toggleMenu",
                "tabs_accordions": r"accordion|tablist|aria-selected|aria-controls",
                "carousel": r"carousel|swiper|slideNext|slidePrev",
                "search_filter": r"search|filter|sort",
            }
            for feature, pattern in patterns.items():
                if re.search(pattern, content, re.I):
                    js_features.add(feature)
            for route in re.findall(r"(?:path|route)\s*[:=]\s*[\"'](/[^\"']*)[\"']", content):
                route_literals.add(route)

    internal_routes = {
        x["href"] for x in links
        if x["href"].startswith("/") or (x["href"] and not urlsplit(x["href"]).scheme and not x["href"].startswith(("#", "mailto:", "tel:")))
    }
    internal_routes.update(route_literals)
    route_list=sorted(internal_routes)[:200]
    return {
        "pages": pages,
        "page_count": max(len(pages), len(route_list)),
        "route_count": len(route_list),
        "component_files": component_files[:300],
        "component_file_count": len(component_files),
        "controls": controls[:500],
        "control_count": len(controls),
        "forms": forms[:100],
        "form_count": len(forms),
        "links": links[:500],
        "internal_routes": route_list,
        "overlays": overlays[:100],
        "responsive_breakpoints": sorted(breakpoints),
        "css_interaction_states": sorted(css_states),
        "script_feature_signals": sorted(js_features),
        "instruction": "This inventory is a source-derived hypothesis. Confirm each feature in Chromium; do not treat absent static signals as proof that a feature is absent."
    }
