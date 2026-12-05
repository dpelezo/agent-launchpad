# Releasing agent-launchpad

A release is a tag. `.github/workflows/release.yml` does the rest:

1. **Build and check:** the tag must equal the package version and the template version, the golden check runs, and the wheel must hold exactly what git tracks.
2. **Publish to TestPyPI.**
3. **Smoke test:** install the package back from TestPyPI on Python 3.11. It must rebuild `example/` byte for byte, and a core-only project from it must pass its lint, types and unit tests.
4. **Publish to PyPI,** after you approve the `pypi` environment.

Publishing uses [Trusted Publishing](https://docs.pypi.org/trusted-publishers/): PyPI trusts this repository's workflow through OIDC, so no API token exists anywhere.

## One-time setup (before the first tag)

Do all three before pushing the first tag. If the `pypi` environment doesn't exist when the workflow runs, GitHub creates it **without** the approval rule.

**1. GitHub environments.** Go to the repository's Settings, then Environments, then New environment.

| Environment | Required reviewers | Deployment branches and tags |
|---|---|---|
| `testpypi` | none | Selected branches and tags: add the tag rule `v*` |
| `pypi` | you (`dpelezo`) | Selected branches and tags: add the tag rule `v*` |

**2. A pending publisher on PyPI.** Go to [pypi.org](https://pypi.org), then Your account, Publishing, and Add a new pending publisher, then GitHub.

| Field | Value |
|---|---|
| PyPI Project Name | `agent-launchpad` |
| Owner | `dpelezo` |
| Repository name | `agent-launchpad` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

**3. The same on TestPyPI** ([test.pypi.org](https://test.pypi.org), a separate account). Use the same values, except **Environment name: `testpypi`**.

A pending publisher reserves the name until the first upload, which creates the project.

## Each release

1. In a PR, set `version` in `pyproject.toml` and `template` in `example/.agent-launchpad.toml` to the new version (a unit test checks they match), and add the release to `CHANGELOG.md`. Merge it.
2. Tag `main` and push the tag (on your machine):
   ```bash
   git checkout main && git pull
   git tag -a v0.1.0 -m "agent-launchpad 0.1.0"
   git push origin v0.1.0
   ```
3. Watch the `release` run. When it reaches **publish to PyPI**, check the smoke test passed, then approve the deployment.
4. Check it: `uvx agent-launchpad --version`.

A version on PyPI can never be uploaded again, even after it's deleted. If something is wrong after publishing, fix it and release the next patch version.
