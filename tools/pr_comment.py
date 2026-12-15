"""Post the test summary on the pull request, or update the comment this job posted before. Used by action.yml.

On a pull_request event that is the event's pull request; on another event (a manual run on a branch) it is the
open pull request from that branch, if there is one.
Reads $SUMMARY_FILE (test-results/summary.md) and adds links to the run and its results artifact. One comment per
workflow job, found again by a hidden marker. Never fails the job: without permission (a pull request from a fork,
or no `pull-requests: write`) it prints a warning instead.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def api(method: str, url: str, token: str, body: dict | None = None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "reaper-sandbox-action"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


def main() -> int:
    env = os.environ
    summary = Path(env.get("SUMMARY_FILE", "test-results/summary.md"))
    if not summary.exists():
        print(f"no {summary}: nothing to comment (did a `test` run?)")
        return 0
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    token = env.get("GITHUB_TOKEN", "")
    repo = env["GITHUB_REPOSITORY"]
    api_url = env.get("GITHUB_API_URL", "https://api.github.com")
    pr = event.get("pull_request") or {}
    if not pr and env.get("GITHUB_REF_TYPE") == "branch":  # e.g. a manual run on a branch: its open pull request
        owner = repo.split("/")[0]
        try:
            found = api("GET", f"{api_url}/repos/{repo}/pulls?state=open&head={owner}:{env.get('GITHUB_REF_NAME', '')}", token)
            pr = found[0] if found else {}
        except (urllib.error.URLError, OSError) as e:
            print(f"::warning::could not look up the pull request: {e}")
    number = pr.get("number")
    if not number:
        print("no pull request for this run: no comment")
        return 0
    marker = f"<!-- reaper-sandbox: {env.get('GITHUB_WORKFLOW', '')} / {env.get('GITHUB_JOB', '')} -->"
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    run = f"{server}/{repo}/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
    sha = (event.get("pull_request") or {}).get("head", {}).get("sha", env.get("GITHUB_SHA", ""))[:7]
    links = [f"[run]({run})"] + ([f"[renders and traces]({env['ARTIFACT_URL']})"] if env.get("ARTIFACT_URL") else [])
    body = f"{marker}\n{summary.read_text(encoding='utf-8').strip()}\n\n<sub>Commit {sha} · {' · '.join(links)}</sub>\n"
    base = f"{api_url}/repos/{repo}/issues"
    try:
        mine = None
        for page in range(1, 11):
            comments = api("GET", f"{base}/{number}/comments?per_page=100&page={page}", token)
            mine = next((c for c in comments if marker in (c.get("body") or "")), None)
            if mine or len(comments) < 100:
                break
        if mine:
            api("PATCH", f"{base}/comments/{mine['id']}", token, {"body": body})
            print(f"updated {mine['html_url']}")
        else:
            print(f"posted {api('POST', f'{base}/{number}/comments', token, {'body': body})['html_url']}")
    except urllib.error.HTTPError as e:
        print(f"::warning::could not comment on the pull request ({e.code} {e.reason}). "
              "Give the job `permissions: pull-requests: write`; pull requests from forks get a read-only token.")
    except (urllib.error.URLError, OSError) as e:
        print(f"::warning::could not comment on the pull request: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
