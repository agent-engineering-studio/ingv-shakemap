# Contributing

Issues and pull requests are welcome.

- Run `make check` before pushing: ruff, `mypy --strict`, pytest and the
  benchmark must be clean, the same gate CI runs. `make help` lists the rest.
- A change in what the library reads on the benchmark's maps fails
  `make benchmark`: if you meant it, `make benchmark-record` and say why.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
- Contributions are accepted under the project's license, Apache-2.0
  (section 5 of the license: inbound = outbound). No separate CLA.
