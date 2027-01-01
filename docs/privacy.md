# Privacy

The program is built so that the photos stay on your machine:

- The originals are mounted read-only and are never modified; the program refuses an `--output` inside the media folder.
- The vision model runs in a local Ollama container. `app`, `editor` and `dev` are on an internal Docker network with no
  route to the Internet; only `ollama` can reach it, to download models. A remote Ollama is refused unless you pass
  `--allow-remote-ollama`.
- The editor's page makes no request outside the editor (fonts included), and the editor accepts only its own `Host` and
  `Origin`, so no other web page open in your browser can use it. The only published port is `127.0.0.1:8080`. It has no
  authentication: see [Access](guides/editor.md#access).
- The working folder (`0700`) holds thumbnails, previews, metadata and descriptions of your photos. Do not publish or
  commit it. Of the evaluation, only `eval_summary.json` is anonymous and meant to be shared.
- The images run as a normal user with no capabilities and no Docker socket; see [Services and networks](reference/docker.md#services-and-networks).
