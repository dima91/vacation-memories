# Launcher

The launcher is a single executable that starts everything and opens the editor in its own window. Every release has it,
as `vacation-memories-X.Y.Z-linux-x86_64` with its `.sha256`, on the GitHub releases page. It needs
Docker Engine with the Compose plugin and Google Chrome on the PC, nothing else (Python is inside the file). Without
Google Chrome the page opens in your default browser (`xdg-open`); then closing the tab tells the launcher nothing,
so finish with "Esci" in the editor, the menu action "Stop Vacation Memories" or `vacation-memories --stop`.

## Install

```sh
sha256sum -c vacation-memories-X.Y.Z-linux-x86_64.sha256     # in the folder of the download
chmod +x vacation-memories-X.Y.Z-linux-x86_64
./vacation-memories-X.Y.Z-linux-x86_64 --install-desktop    # adds "Vacation Memories" to the applications menu
```

The menu entry points to the file where it is, so run `--install-desktop` again if you move it. Then a double click
works.

## The first start

On the first start the window asks the folders (the vacations, where to write the projects and videos, the music), the
time zone, the vision model and whether to use the Intel GPU and the SELinux setting (both already set to what it finds on
the machine), and saves the answers in `~/.config/vacation-memories/`. Then it downloads the application image from Docker
Hub, starts the editor and Ollama, downloads the vision model (about 3.3 GB) and shows the editor when all is ready: the
downloads happen once and can take many minutes. If Ollama does not start or the model cannot be downloaded, the window
says so and opens the editor anyway, which works without it. The folder for the projects and videos must be new, empty or already used by
the application, not the home folder itself and not inside the folder of the vacations. Your repository `.env` is not
used by the launcher. The launcher creates the volume `vacation-ollama-models` if it is missing (`docker volume create`,
harmless when it exists). For the command line and the `evaluate` commands use the repository (see
[Installation](installation.md)).

## Closing

To finish, press "Esci" in the editor (it asks first) or close the window: either way
the containers are stopped, even while they are still starting, and a dialog shows them stopping. "Esci" keeps the same
window; after you close the window a small one takes its place. It goes away only when every container is stopped; if
some may still be running it stays and says so: then run `--stop`.

## Options

| Option | What it does |
| --- | --- |
| (none) | starts the editor and opens its window |
| `--reconfigure` | asks the folders and settings again; the same as "Change folders and settings" in the menu entry |
| `--stop` | stops a running launcher and its containers; the same as "Stop Vacation Memories" in the menu entry |
| `--browser PATH` | uses another Chrome: a command or a path (or the `LAUNCHER_BROWSER` variable) |
| `--install-desktop` | adds the launcher to the applications menu |
| `--uninstall` | removes what the launcher left on the computer (see below); `--remove-images`, `--remove-models`, `--remove-work-data`, `--all` and `--yes` go with it |
| `--self-check` | checks that the files it carries are all there |
| `--version` | prints the version |

The log is `~/.config/vacation-memories/launcher.log`.

## Uninstall

To remove what the launcher left on the computer, run `--uninstall`: it stops the launcher, removes the containers and
the networks, deletes `~/.config/vacation-memories/`, `~/.local/share/vacation-memories/` (the extracted files and the
default music folder) and the menu entry. Add `--remove-images` for the Docker images, `--remove-models` for the Docker
volume `vacation-ollama-models` (the AI models, several GB, shared with an installation from the repository) and
`--remove-work-data` for the projects and the **exported videos** in the work folder (only what the application wrote
there: in `projects/`, only the folders of its projects; it asks for a confirmation, or add `--yes`).
`--all` is the three together. The folders with the vacations and the music are never touched.

## Another PC

The file embeds `compose.yaml` and the files it needs, so it can be copied to another PC on its own. It is built on an
old glibc and runs on any Linux x86-64 with a newer one.
To build it yourself, see [Releasing](../development/releasing.md#building-the-image-and-the-launcher).
