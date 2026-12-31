import json
import urllib.error
import urllib.request

SUPPORT = "00000000-0000-4000-8000-000000000010"


def req(method, path, token=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(
        f"http://localhost:8000{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(r) as resp:
            raw = resp.read().decode()
            return resp.status, raw[:500], (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:
            parsed = None
        return e.code, raw[:800], parsed


def main():
    st, _, login = req(
        "POST",
        "/api/v1/auth/login",
        body={"email": "alice@demo.evalastra", "password": "DemoPass123!"},
    )
    print("login", st)
    token = login["access_token"]

    st, _, created = req(
        "POST",
        f"/api/v1/teams/{SUPPORT}/suites",
        token,
        {"name": "Draft debug2", "description": "d"},
    )
    print("create", st, created)
    dv = created["dataset_version_id"]

    bad = (
        '[\n  {"name":"Capital","case_type":"single_turn","input":'
        '"What is the capital of France?","expected":"Paris"}\n]\nextra'
    )
    print(
        "bad",
        req(
            "POST",
            f"/api/v1/teams/{SUPPORT}/dataset-versions/{dv}/import",
            token,
            {"format": "json", "content": bad, "dry_run": False},
        )[:2],
    )
    print(
        "good",
        req(
            "POST",
            f"/api/v1/teams/{SUPPORT}/dataset-versions/{dv}/import",
            token,
            {
                "format": "json",
                "content": json.dumps(
                    [
                        {
                            "name": "Capital",
                            "case_type": "single_turn",
                            "input": "hi",
                            "expected": "Paris",
                        }
                    ]
                ),
                "dry_run": False,
            },
        )[:2],
    )
    print(
        "cases add",
        req(
            "POST",
            f"/api/v1/teams/{SUPPORT}/dataset-versions/{dv}/cases",
            token,
            {
                "cases": [
                    {
                        "name": "C1",
                        "case_type": "single_turn",
                        "input": "x",
                        "expected": "y",
                    }
                ]
            },
        )[:2],
    )


if __name__ == "__main__":
    main()
