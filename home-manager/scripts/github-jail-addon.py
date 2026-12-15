"""mitmproxy addon: GitHub allowlist, passthrough everything else.

Hosts in GITHUB_HOSTS are MITM'd and inspected. Other hosts are TLS-tunnelled
untouched (`ignore_connection = True` in tls_clienthello).

Policy on intercepted requests:
  - GET  /repos/{repo}/pulls[/...]              allowed if repo in ALLOWED_REPOS
  - GET  /repos/{repo}/issues/{n}/comments      allowed if repo in ALLOWED_REPOS
  - POST /graphql                               ALLOWED FOR NOW (TODO: parse)
  - everything else                             403

This is a dev-mode addon. It logs every intercepted request to stderr so we
can see what gh/curl actually do and tighten the allowlist from evidence.
"""
import re
import sys

from mitmproxy import http, tls

GITHUB_HOSTS = {
    "api.github.com",
    "github.com",
    "raw.githubusercontent.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
}

ALLOWED_REPOS = {
    "odoo/upgrade",
    "odoo/odoo",
    "odoo-dev/odoo",
    "odoo/enterprise",
    "odoo-dev/enterprise",
    "odoo/industry",
    "odoo/upgrade-util",
    "odoo-dev/upgrade-util",
    "odoo/upgrade-ci",
    "mrrose765/odup"
}

ALLOWED_REST_PATHS = [
    re.compile(r"^/repos/([^/]+/[^/]+)/pulls(/|$)"),
    re.compile(r"^/repos/([^/]+/[^/]+)/pulls/\d+/[^/]+(/|$)"),
    re.compile(r"^/repos/([^/]+/[^/]+)/issues/\d+/comments(/|$)"),
    re.compile(r"^/repos/([^/]+/[^/]+)/commits/[^/]+/(check-runs|status)(/|$)"),
]


def log(msg: str) -> None:
    print(f"[github-jail] {msg}", file=sys.stderr, flush=True)


def _repo_allowed(slug: str) -> bool:
    return slug.lower() in ALLOWED_REPOS


def tls_clienthello(data: tls.ClientHelloData) -> None:
    sni = data.client_hello.sni or ""
    if sni not in GITHUB_HOSTS:
        data.ignore_connection = True


def _deny(flow: http.HTTPFlow, reason: str) -> None:
    import json

    log(f"DENY {flow.request.method} {flow.request.pretty_host}{flow.request.path} :: {reason}")
    msg = f"[github-jail]: {reason}"
    if flow.request.path.split("?", 1)[0] == "/graphql":
        # GraphQL clients (gh included) expect HTTP 200 with errors in-band.
        flow.response = http.Response.make(
            200,
            json.dumps({"errors": [{"message": msg, "type": "FORBIDDEN"}]}).encode(),
            {"Content-Type": "application/json"},
        )
    else:
        # REST clients read `.message` from the body.
        flow.response = http.Response.make(
            403,
            json.dumps({"message": msg, "documentation_url": ""}).encode(),
            {"Content-Type": "application/json"},
        )


def _allow(flow: http.HTTPFlow, note: str = "") -> None:
    log(f"ALLOW {flow.request.method} {flow.request.pretty_host}{flow.request.path} {note}".rstrip())


def request(flow: http.HTTPFlow) -> None:
    host = flow.request.pretty_host
    if host not in GITHUB_HOSTS:
        return

    method = flow.request.method
    path = flow.request.path.split("?", 1)[0]

    if method == "GET":
        for pat in ALLOWED_REST_PATHS:
            m = pat.match(path)
            if m:
                repo = m.group(1)
                if not _repo_allowed(repo):
                    _deny(flow, f"Not allowed to access repo '{repo}'")
                    return
                _allow(flow, f"(repo={repo})")
                return
        _deny(flow, f"Not allowed to access '{method} {path}'")
        return

    if method == "POST" and path == "/graphql":
        _handle_graphql(flow)
        return

    _deny(flow, f"Not allowed to access '{method} {path}'")


_MUTATION_RE = re.compile(r"(?m)^\s*mutation\b|\bmutation\s*[({]")
_HARDCODED_REPO_RE = re.compile(
    r"""repository\s*\(\s*owner\s*:\s*["']([^"']+)["']\s*,\s*name\s*:\s*["']([^"']+)["']""",
    re.IGNORECASE,
)


def _handle_graphql(flow: http.HTTPFlow) -> None:
    import json

    try:
        body = json.loads(flow.request.get_text() or "{}")
    except json.JSONDecodeError:
        _deny(flow, "Not allowed: GraphQL body is not valid JSON")
        return

    query = body.get("query", "") or ""
    variables = body.get("variables", {}) or {}

    if _MUTATION_RE.search(query):
        _deny(flow, "Not allowed: GraphQL mutations are forbidden")
        return

    # gh is inconsistent: some queries use `variables.repo`, others `variables.name`.
    owner = variables.get("owner")
    repo_name = variables.get("repo") or variables.get("name")
    if owner and repo_name:
        slug = f"{owner}/{repo_name}"
        if not _repo_allowed(slug):
            _deny(flow, f"Not allowed to access repo '{slug}'")
            return
        _allow(flow, f"(graphql repo={slug})")
        return

    # No variable-scoped repo → look for hardcoded repo refs in the query string.
    hardcoded = _HARDCODED_REPO_RE.findall(query)
    if hardcoded:
        for o, n in hardcoded:
            if not _repo_allowed(f"{o}/{n}"):
                _deny(flow, f"Not allowed to access repo '{o}/{n}'")
                return
        _allow(flow, f"(graphql hardcoded repos={hardcoded})")
        return

    # Query references no repo (e.g. `viewer { login }`). Reject — not needed for PR work.
    _deny(flow, "Not allowed: GraphQL query has no repo scope")
