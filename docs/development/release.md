# Release process (images → GHCR)

Evalastra app images are built by [`.github/workflows/docker-publish.yml`](../../.github/workflows/docker-publish.yml) and published to **GitHub Container Registry** (`ghcr.io`).

## Images

| Image | Notes |
| --- | --- |
| `ghcr.io/<owner>/evalastra-backend` | API server |
| `ghcr.io/<owner>/evalastra-evaluation-worker` | Same build as backend (worker entrypoint at runtime) |
| `ghcr.io/<owner>/evalastra-frontend` | Web UI |
| `ghcr.io/<owner>/evalastra-mock-agent` | Demo agent |

`<owner>` is the lowercase GitHub org/user (for this repo: `orynloproj`).

## When images are published

| Git event | Example image tags |
| --- | --- |
| Push / merge to `main` | `latest`, `main`, short SHA, full SHA |
| Push to `release/**` | branch-derived tag (e.g. `release-0.0.1`), SHA |
| Push of semver tag `v*.*.*` | `v0.0.1`, `0.0.1`, `0.0`, SHA |

`latest` is updated **only** from `main`, not from release tags.

## Suggested release flow

1. **Cut a release branch** from the commit you want to ship:

   ```bash
   git checkout main
   git pull
   git checkout -b release/0.0.1
   git push -u origin release/0.0.1
   ```

   The workflow builds pre-release images tagged from the branch name (useful for staging).

2. **Stabilize** on the release branch (fixes, version bumps). Merge fixes back to `main` as needed.

3. **Tag the release** on the release branch (or on `main` if you tag from there):

   ```bash
   git checkout release/0.0.1
   git tag -a v0.0.1 -m "Evalastra v0.0.1"
   git push origin v0.0.1
   ```

   Pushing `v0.0.1` triggers Docker publish with version tags on every image.

4. **Optional:** create a GitHub Release from that tag in the UI or with `gh release create v0.0.1`.

## Pull a release

```bash
echo "$GH_TOKEN" | docker login ghcr.io -u USERNAME --password-stdin

docker pull ghcr.io/orynloproj/evalastra-backend:v0.0.1
docker pull ghcr.io/orynloproj/evalastra-frontend:v0.0.1
docker pull ghcr.io/orynloproj/evalastra-mock-agent:v0.0.1
docker pull ghcr.io/orynloproj/evalastra-evaluation-worker:v0.0.1
```

Pin deploys to the **`v*`** tag (or digest), not `latest`.

## Manual rebuild

Actions → **Docker publish** → **Run workflow** (uses the selected branch/tag’s ref rules).

## Permissions

The workflow uses `GITHUB_TOKEN` with `packages: write`. First publish creates GHCR packages under the org/user; adjust package visibility in GitHub **Packages** if you need public pulls.
