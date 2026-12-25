# Serving Qwen3.8-27B on NC State ARC

The model runs on an ARC GPU node. The runner, Saleor, Postgres and all results stay on the
runner machine, which reaches the model through an SSH tunnel. No Brev instance is involved.

## Rules this setup follows

- Nothing runs on the login node except Slurm commands and SSH forwarding.
- Use `salloc` with an explicit time limit, and release the node when done.
- Large files go in one BeeGFS folder, `/mnt/beegfs/$USER/migrationlab`. BeeGFS is shared and
  not backed up, so only re-downloadable files belong there. Logs go in `~/migrationlab-logs`.
- vLLM listens on `127.0.0.1` and needs a key, because other users could share the node.

## Contents of the BeeGFS folder

| Folder | What |
|---|---|
| `models/Qwen3.8-27B-FP8` | Weights, 30.9 GB, revision `c3a462cc3d38cf351f3b26cbd763469eeb74ef81` |
| `python`, `venv`, `bin` | Self-contained Python 3.12, vLLM 0.27.1, `uv` |
| `cache`, `tmp` | Download and compile caches |

The Python is self-contained because ARC nodes do not all have the same system Python.

## Start a session

1. Connect the NC State VPN.
2. Copy `scripts/arc/serve_qwen.sh` to `~/migrationlab-logs/` on ARC.
3. Start the server from the login node. It stops when this command ends or the time runs out:

   ```bash
   salloc -p rtx6000 -N 1 -n 1 -c 8 -t 02:00:00 srun -n 1 bash migrationlab-logs/serve_qwen.sh
   ```

   **Check the time limit.** On 2026-12-24 ARC replaced `-t 02:00:00` with 6 hours on this
   partition. Look at it with `squeue -u $USER -o "%i %l %L"`, and lower it on your own job with
   `scontrol update jobid=<id> TimeLimit=02:00:00`.

   Keep `-n 1`: `srun` starts one copy of the script per task.
4. Copy `serving.env` and `endpoint.key` from `~/migrationlab-logs/` to a private folder on the
   runner machine. Never commit the key.
5. Run reviews with `scripts/arc/run_batch.py` (see its `--help`).

## Remove everything

Stop the job first, then run this from a compute node, not the login node:

```bash
rm -rf /mnt/beegfs/$USER/migrationlab
```
