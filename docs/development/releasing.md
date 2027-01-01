# Releasing

## Continuous integration

The GitHub Actions workflow `.github/workflows/ci.yml` runs the same commands as [Testing](testing.md), in the same containers:

| When | What runs |
| --- | --- |
| push to `main`, `develop`, `release/**`; every pull request; tags `v*` | three jobs in parallel, `scripts/test-all.sh --only <step>`: `pytest`; the interface (`npm run check` and `npm test`); the browser tests (Playwright) |
| pull requests; tags `v*` | also `scripts/test-docker.sh` |
| tags `v*`, after both of the above pass | publishes the `runtime` image on Docker Hub (`publish-image` job) |
| tags `v*`, after the image | builds the launcher and creates the GitHub release with it (`release` job) |

On a tag `vX.Y.Z` the workflow also checks that `X.Y.Z` is the `__version__` of the package. The tests with the real
model (`-m ollama`) do not run in CI: `scripts/test-all.sh` runs them only with `--with-ollama`, which needs the model in the Docker volume.

**Releasing.** The `publish-image` job builds the `runtime` target and pushes `<IMAGE_NAME>:X.Y.Z` and
`:sha-<commit>`, plus `:X.Y`, `:X` and `:latest` unless the version is a pre-release (`X.Y.Z-rc1`). Both jobs call
`scripts/build.sh`; the tags come from `scripts/ci_image_tags.sh`, which also refuses an unusable name or tag. Set up once, on GitHub (Settings → Secrets and
variables → Actions) and on Docker Hub:

| Where | Name | Value |
| --- | --- | --- |
| Variable | `IMAGE_NAME` | `<namespace>/vacation-memories`, lowercase, **without** `docker.io/`. Only the namespace is read: `scripts/build.sh` always names the image `vacation-memories` |
| Secret | `DOCKERHUB_USERNAME` | your Docker Hub user |
| Secret | `DOCKERHUB_TOKEN` | an access token of that account with read and write permission |

The Docker Hub repository must exist and be public, so that the launcher pulls without a login. The `release` job needs
nothing else: it uses the token of the workflow.

Then the `release` job builds the launcher with `IMAGE_REPO` set to `IMAGE_NAME` and the version of the tag, and creates
the GitHub release `vX.Y.Z` with the files `vacation-memories-X.Y.Z-linux-x86_64` and `….sha256`. The notes of the
release are the section `## [X.Y.Z]` of `CHANGELOG.md`; a version with a hyphen (`0.2.0-rc1`) is marked as a
pre-release. If the release already exists, its notes are replaced and its files are uploaded again.

To release:

1. rename `[Unreleased]` in `CHANGELOG.md` to `[X.Y.Z] - date`, and raise `__version__` to `X.Y.Z`;
2. merge into `main`, tag `vX.Y.Z` and push the tag.

To try a version before it is final, release a candidate first, from the branch `release/X.Y.Z`:

1. do step 1 above with the version `X.Y.Z-rc1`;
2. tag `vX.Y.Z-rc1` on that branch, without merging it into `main`, and push the branch and the tag. `main`, the
   documentation site and the `latest` image stay on the last final version;
3. fix on the same branch what the trial finds, and make an `-rc2` if the fix touches
   [what stays compatible](../reference/stability.md);
4. when it is good, set the version to `X.Y.Z`, rename the same changelog section to `[X.Y.Z] - date`, and go on with
   step 2 above. Then merge the branch into `develop` too.

The `tests` job fails right away, before anything is published, if the tag does not match `__version__` or the changelog
has no section with content for the version (`scripts/ci_release_notes.sh`).

## Documentation site

`.github/workflows/docs.yml` builds the site from `docs/` and `mkdocs.yml` with Zensical, in the `docs` container. A pull
request that touches them only builds it, and a broken link fails the build; a push to `main` also publishes it on
<https://dima91.github.io/vacation-memories/>. So the site describes what is on `main`. Set up once, on GitHub: Settings →
Pages → Source: "GitHub Actions". To publish again without a change, run the workflow by hand ("Run workflow", on `main`).

To build it on your PC, into `./site`:

```sh
docker compose --profile dev build docs      # once, and after changing requirements-docs.txt
docker compose run --rm -T docs
```

## Image version

The image carries its version in the label `org.opencontainers.image.version` and in `IMAGE_VERSION`, and
`doctor` prints it with the FFmpeg version. Set it at build time:

```sh
APP_VERSION=1.0.0 docker compose build app      # or APP_VERSION in .env
docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' vacation-memories:local
```

Without `APP_VERSION` the label is `dev`. The base image is pinned by tag, not by digest: the `PYTHON_IMAGE` default
of the `Dockerfile` is `python:3.12-slim-bookworm`, so a new build picks up the security updates of that tag, and two
builds of the same version can differ in the base layers. To pin an exact base, build with `docker build --target runtime --build-arg
PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:<digest> .` (read the digest with
`docker buildx imagetools inspect python:3.12-slim-bookworm`). The image is built for the
architecture of the machine; for another one use `docker buildx build --platform linux/arm64 --target runtime ...`. A dependency
without a wheel for that architecture makes the build fail.

## Building the image and the launcher

To build them yourself, use `scripts/build.sh` (the same script the CI runs). It needs the Docker CLI, git and the
`dev` profile of `compose.yaml`:

```sh
scripts/build.sh yourname v1.0.0                  # image yourname/vacation-memories + dist/vacation-memories-1.0.0-linux-x86_64
docker login && scripts/build.sh yourname v1.0.0 --push   # also push every image tag
scripts/build.sh yourname develop --skip-launcher        # only the image, tagged :develop
scripts/build.sh --clean-by-ns yourname                  # remove the local yourname/vacation-memories:* tags (asks first)
scripts/build.sh --clean-by-version develop --yes        # remove every */vacation-memories:develop; with both flags, only their AND
```

`--skip-image` builds only the launcher, which pulls `yourname/vacation-memories:<version>`, so that image must exist
on Docker Hub. The image tags are: for `vX.Y.Z` the tags `X.Y.Z`, `X.Y`, `X` and `latest`; for a pre-release
(`vX.Y.Z-rc1`) only `X.Y.Z-rc1`; for any other ref (`develop`, `feature/x`) its name made usable as a tag
(`feature-x`); and always `sha-<commit>`. The launcher file and its `.sha256` are written in `dist/`.

A change to `requirements-launcher.txt` needs
`docker compose --profile dev build launcher-build`.
