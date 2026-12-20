# Evidence for DISCOVERY.md and BENCHMARK.md

Raw outputs and the throwaway scripts that produced them on 2026-12-01. These are
measurement probes, not product code; S1 replaces them with `arailctl dev probe`
and `arailctl dev bench`.

- `tool-session/`: the 20-call tool session. `results.jsonl` is Ollama (the first
  line is an early smoke run of `qwen2.5:7b`), `results3.jsonl` is llama.cpp,
  `mlx-server-error.txt` is the tail of the `mlx_lm.server` log.
- `deep-probe/probe.json`: `arail.deep_probe --json` output (1 of 5).
- `replay/`: the seven-task replay. One `results-*` and one `ledger-*` file per
  variant (`exact` = A, `lines` = B, `lines-nudge` = C). `tasks.json` lists all ten
  candidates, with the three dropped ones marked `excluded`.

Paths inside the scripts are absolute to the machine they ran on.
