# What stays compatible

Versions follow [Semantic Versioning](https://semver.org/). From 1.0.0, what is listed here keeps working in every 1.x
version, and a change that breaks it waits for 2.0.0.

## Stable until 2.0.0

| What | The promise |
| --- | --- |
| The commands and options of the [command line](cli.md), and the options of the [launcher](../guides/launcher.md#options), written in full | they keep their name and meaning. New ones may appear. Not `bench` and `evaluate`, see below |
| The [exit codes](cli.md#exit-codes) | each keeps its meaning |
| The keys of the [configuration file](configuration.md), also as `VACATION_MEMORIES_…` variables, and the variables of `.env` | they keep their name and meaning, those of `[selection]` included |
| [`edit_plan.json`](edit-plan.md) | every 1.x version reads the plans of schema 1 to 5, and the plans of earlier 1.x versions. An older version may refuse the plan of a newer one |
| The projects of the editor | a newer 1.x version opens them, with their settings and their plan |

## What may change in any version

- The default values, and the moments chosen: the same photos may give a different video after an update. A plan you
  already have does not change by itself.
- `bench` and `evaluate`, which are tools to develop the program.
- The [API of the editor](api.md).
- The other files of the [working folder](working-folder.md). The cache rebuilds itself when its format changes, and
  `--resume` may refuse a run that another version started.
- The text of the messages and of the log, and the Python modules.
- The images and the compose files. Update them together, as in [Updating](../guides/installation.md#updating).

## How something is removed

The [changelog](https://github.com/dima91/vacation-memories/blob/main/CHANGELOG.md) marks it as deprecated in a 1.x
version, and says what to use instead. It keeps working until 2.0.0.
