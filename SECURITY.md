# Security policy

## Supported versions

Only the [latest release](https://github.com/dima91/vacation-memories/releases/latest) gets security fixes. There are no
fixes for older versions: please update first.

## Reporting a vulnerability

Please do not open a public issue. Report it in private on GitHub: the **Security** tab of the repository, then
[**Report a vulnerability**](https://github.com/dima91/vacation-memories/security/advisories/new).

Include:

- the version (`--version`) and how you run it: launcher, editor or command line;
- the steps to reproduce it, and what an attacker gains;
- a fix, if you have one in mind.

Do not include personal photos, or anything from your working folder (`WORK_DIR`): it holds thumbnails, file names and
descriptions of your photos. Reproduce the problem on
[synthetic media](docs/guides/installation.md#steps) instead.

This project is maintained by one person in their spare time, so no response time is promised.

## What the program protects

The photos must not leave the machine and the originals must not change. In short:

- the media and the music are mounted read-only;
- `app` and `editor` are on a network without a route to the Internet, and run without root, capabilities or the Docker
  socket, on a read-only filesystem;
- the editor publishes one port, on `127.0.0.1`, and refuses requests that do not come from its own page (`Host` and
  `Origin` checks, no CORS);
- the working folder has private permissions (`0700`).

More in [Privacy](docs/privacy.md) and [Docker](docs/reference/docker.md#services-and-networks). A way around one of these
is a vulnerability: please report it.

## Known limits, by design

These are documented choices, not vulnerabilities:

- **The editor has no password.** Any user of the same machine can open it and see the photos: run it only on a machine
  whose users you trust (see [Access](docs/guides/editor.md#access)).
- **Making the editor reachable from other machines is not supported.** Use an SSH tunnel, never a public port.
- **A remote Ollama receives the photos over plain HTTP.** It is refused unless you pass `--allow-remote-ollama`; the
  compose files allow it only for the container on the internal network.
- **Whoever can run Docker controls the machine.** The launcher needs a user in the `docker` group, like any Docker program.
