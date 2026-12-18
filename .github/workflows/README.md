# `.github/workflows`

This folder contains the repository's GitHub Actions workflows for CI, releases, publishing, Pages deployment, and repository maintenance.

- [Contents](#contents)
  - [CI, quality, and synchronization](#ci-quality-and-synchronization)
  - [Release and publishing](#release-and-publishing)
  - [Documentation and repository maintenance](#documentation-and-repository-maintenance)
- [Editing guidance](#editing-guidance)
  - [Develop rebase synchronization](#develop-rebase-synchronization)
  - [Dependabot requirements regeneration](#dependabot-requirements-regeneration)
  - [Maven Central bundle validation](#maven-central-bundle-validation)
- [Related files](#related-files)

## Contents

### CI, quality, and synchronization

- `ci.yml` - primary multi-language CI pipeline
- `codeql.yml` - security analysis
- `multi-language-sync.yml` - cross-language sync validation
- `validate-pr-target.yml` - PR target enforcement
- `sync-develop-on-merge.yml` - rebase `develop` onto `main` after a push to `main`, or on a manual run from `main`

### Release and publishing

- `auto-release.yml` - release automation
- `auto-version-bump.yml` - version bump automation
- `maven-publish.yml` - Java package publishing
- `python-publish.yml` - Python package publishing
- `docker-publish.yml` - container publishing
- `publish-ml1-assets.yml` - release-independent ML1 OCI package publishing
- `build-openlinktoken-cli.yml` - CLI build artifacts

### Documentation and repository maintenance

- `deploy-pages.yml` - GitHub Pages deployment
- `retarget-pr-to-develop.yml` - branch-target hygiene
- `release-context.yml` - release context support
- `copilot-setup-steps.yml` - Copilot setup wiring

## Editing guidance

- Prefer reusable setup from [`../actions/`](../actions/README.md) instead of duplicating toolchain setup in every workflow.
- Review permissions, triggers, and branch targeting whenever you change a workflow.
- Keep workflow behavior aligned with repo standards from [`../instructions/`](../instructions/README.md).

### Develop rebase synchronization

[`sync-develop-on-merge.yml`](./sync-develop-on-merge.yml) uses the release bot App
token to rebase `develop` onto the latest `main`, without adding a merge commit.
Runs are serialized. An explicit force-with-lease checks the fetched `develop`
SHA before pushing, so a concurrent update cannot be overwritten. Conflicts and
rejected pushes fail the workflow; resolve them manually before retrying.

Repository rules must explicitly permit the release bot's direct,
non-fast-forward updates to `develop`. This workflow does not change those rules.
Rebasing changes commit SHAs on `develop`; developers must reconcile local
branches and open PRs with the rewritten history. Manual recovery runs must select
`main`, and workflow changes must reach `main` before automatic runs use them.

### Dependabot requirements regeneration

[`dependabot-requirements-workflow.yml`](./dependabot-requirements-workflow.yml)
uses the root `dev` dependency group as the canonical source for shared
cryptography, jwcrypto, pycryptodome, notebook, and pytest pins. It synchronizes
the four workspace package manifests before resolving and exporting requirements,
and includes those exact manifests in the generated-file allowlist.

The workflow retains its separate unprivileged regeneration and privileged apply
jobs. Public repositories must have an administrator-approved Actions policy
permitting `pull_request_target`; otherwise GitHub rejects the run before any job
starts. Do not change triggers to bypass that policy. The Python 3.12 CI job runs the
regression tests in [`../../tools/test_dependabot_requirements.py`](../../tools/test_dependabot_requirements.py).

### Maven Central bundle validation

The `central-release` profile in [`../../lib/java/pom.xml`](../../lib/java/pom.xml)
uses Central Publishing Plugin 0.12.0, which removes Maven 3.10 local repository
metadata from publication bundles. Older plugin versions can leave
`maven-metadata-local.xml` files in the bundle, causing Central to reject it with
“Bundle has content that does NOT have a .pom file”.

To generate a bundle without uploading or requiring signing credentials, run:

```bash
mvn -B -f lib/java/pom.xml clean deploy -Pcentral-release \
  -DskipUpload=true -Dgpg.skip=true -Dmaven.test.skip=true
unzip -l lib/java/target/central-publishing/central-bundle.zip
```

The unsigned bundle is for local inspection only, not publication. Confirm that
all three modules have versioned POMs and that no `maven-metadata*.xml` or
`_remote.repositories` files remain. Actual publication must retain GPG signing.
The publishing workflow checks out the release tag, so rerunning an old release
without a separate recovery procedure still uses that tag's plugin version.

## Related files

- Shared composite actions: [`../actions/`](../actions/README.md)
