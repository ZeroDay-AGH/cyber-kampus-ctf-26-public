# SkeldHub: infrastructure (organisers only)

One shared Gitea for all players. Each player gets a private repo (read-only) cloned
from `template-repo/`. Opening an issue runs `.gitea/workflows/triage.yml` on the
shared runner. Everything is in one `docker compose`; nothing is installed on the
host and nothing touches the host Docker socket.

```
 players ──HTTP──► gitea ◄──── runner (act_runner) ──► jobguard ──► dind (inner dockerd)
                   (SQLite)    no Docker socket        policy proxy   privileged, no network,
                                                                      default runtime gVisor
                                                                        │
                                       job container: skeld-job:1, runtime runsc (gVisor),
                                       network skeld-jobs (internal, no ICC, no gateway),
                                       256 MB / 0.5 CPU / 128 pids, no caps
```

## Operating it

Quick start and everyday commands: [`README.md`](README.md) (`./skeldhub.sh ...`).
All settings live in `.env` (template with comments: `.env.example`).

Lower-level tool (what `skeldhub.sh` calls), for special cases:

```bash
python3 scripts/skeldctl.py add-player NAME [-p PASSWORD]   # account without the panel
python3 scripts/skeldctl.py add-random N                    # test accounts -> scripts/players.csv
python3 scripts/skeldctl.py avatars                         # re-apply crewmate avatars + org logo
python3 scripts/skeldctl.py crewreg-token                   # rotate the registration panel token
```

Debugging jobs: `docker compose exec dind docker ps -a` (job containers live only there).

Local debugging without gVisor: `JOB_RUNTIME=runc` in `.env`. jobguard logs a warning.
Never use this on the server.

## Files

| Path | What |
|---|---|
| `skeldhub.sh` | the control script (start, stop, test, players, reset...) |
| `.env.example` | every setting, commented; copied to `.env` by `./skeldhub.sh setup` |
| `docker-compose.yaml` | proxy, crewreg, gitea, runner, jobguard, dind, networks; limits come from `.env` |
| `proxy/Caddyfile` | front door on `HTTP_PORT`: `/register*` -> crewreg, everything else -> gitea |
| `crewreg/` | self-service registration panel; uses `skeldctl.add_player` with an admin API token (`CREWREG_TOKEN`, created by `./skeldhub.sh start`) |
| `gitea/` | Gitea image with the Skeld theme baked in (`custom/`): `theme-skeld.css` ("Skeld hull": Gitea Dark + navy tint, cyan accent, hazard stripe, red Emergency "New Issue"), ship logo, landing page `templates/home.tmpl`, "Ejected" 404 `templates/status/404.tmpl`. Colours/decoration only: no layout changes, nothing hidden |
| `scripts/avatars/` | crewmate avatars per colour; players get the colour from their name (`crewmate-<colour>-xxxx`) |
| `runner/config.yaml` | act_runner template (capacity/timeout from `.env`), cache off, talks to jobguard |
| `jobguard/main.go` | Docker API policy proxy (see below) |
| `dind/` | inner dockerd + pinned gVisor; job image rootfs (alpine + bash, git, curl, jq; no Node, so `run:` steps only) is imported as `skeld-job:1` at start; creates network `skeld-jobs` |
| `template-repo/` | content of every player repo (the challenge goes here) |
| `scripts/skeldctl.py` | bootstrap + player management (stdlib only) |
| `scripts/selftest.py` | isolation + pipeline checks as a real player |
| `flag.txt` | static flag, stored as Actions secret `FLAG` in every player repo |

## Registration (`/register`)

- Players pick a nickname: 3–20 chars, lowercase letters, digits, single dashes; a list of reserved
  names (admin, mira-hq, skeld-*, Gitea routes...) is refused. The panel creates exactly what
  `skeldctl.py add-player` creates and shows the random password once. No e-mail, so a lost
  password = `skeldctl.py reset-password NAME`.
- No per-IP limits on purpose (onsite CTF, shared wifi). `MAX_PLAYERS` (default 500) is a global cap.
- At most 4 accounts are created at the same time; tested: 40 registrations at once in ~9 s;
  5 simultaneous registrations of one nickname -> exactly one account.
- The panel holds an admin API token (not the admin password), is not reachable from jobs,
  runs read-only, no capabilities, non-root, and logs no passwords.

## Isolation between players

- Players are **restricted** users: they see only repos they were explicitly added to.
- All users/orgs/repos are private; explore pages need sign-in; user/org/code explore pages are off.
- Player = read-only collaborator on `mira-hq/skeld-<name>`: can read code, open issues,
  see Actions logs. Can't push, re-run, dispatch, add webhooks or read secrets.
- Players can't create repos, orgs, forks or migrations, so they can't run their own workflows.
- `GITEA_TOKEN` inside jobs is clamped org-wide to read-only (set by `skeldctl.py bootstrap`).

## Job sandbox: why jobguard exists

act_runner appends `container.options` from the **workflow** after the runner's own
options, and `services:` containers don't get the runner's options at all. Anyone who
can change a workflow could ask for `--runtime=runc --cap-add=SYS_ADMIN --pid=host`.
So the runner never gets a Docker socket. It talks to `jobguard`, which talks to the
inner dockerd in `dind` (gVisor is also that daemon's default runtime), and:

- allows only the Docker endpoints act needs (no image pulls, no network changes, no builds),
- on every container create: forces runtime `runsc`, network `skeld-jobs`, `CapDrop=ALL`,
  `no-new-privileges`, memory/CPU/pids limits, no restart; rejects privileged, `CapAdd`,
  bind mounts, host/container namespaces, devices, port bindings and any unknown HostConfig field;
  allows only image `skeld-job:1`,
- mounts: only the job's own volumes; act's shared `act-toolcache` volume becomes a tmpfs
  (otherwise one player's job could leave files for the next one),
- per-container/exec/volume calls only work on objects jobguard created (label `skeldhub.jobguard=1`),
- refuses to start if `runsc` isn't installed or the job network isn't internal.

Network `skeld-jobs` is `internal` with ICC off and `gateway_mode=isolated`: jobs can't
reach the internet, the host, Gitea, jobguard, other challenges or each other.
**If the challenge needs the job to talk to Gitea, that's a deliberate change here.**

### Why dind and not the host Docker

- Nothing to install on the host; gVisor version is pinned in `dind/Dockerfile`.
- jobguard/runner never see the host Docker socket, so a bug there can't reach other
  challenges on the server. Job containers don't show up in the host `docker ps`.
- `dind` limits (3 GB / 4 CPU / 4096 pids) cap all jobs together; `dind` has no network.
- Trade-off: `dind` is privileged. Escaping to the host needs a gVisor escape first
  and then lands in a privileged container (with gVisor installed on the host instead,
  there would be one more confinement layer after a gVisor escape).

Tested with a malicious workflow (`--runtime=runc`, `SYS_ADMIN`, `--pid=host`,
`--network=host`, `/:/host`, other jobs' volumes, other images, privileged services):
all blocked. A fork bomb kills only that job's gVisor sandbox; nothing is left behind.

## Resources

Idle: gitea ~100–130 MB, dind ~47 MB, runner ~10 MB, jobguard ~7 MB (≈ 200 MB total).
Each running job max 256 MB / 0.5 CPU, 8 jobs at once, all jobs together max 3 GB (dind limit).

**Disk:** the inner Docker lives on its own XFS image (`dind/entrypoint.sh`), recreated on every
`dind` start and capped at `DIND_DISK_SIZE` (default 10G). That is the most host disk all jobs
together can ever use. Each job container's rootfs is also capped at 1 GB (`overlay2.size` +
XFS project quota, `dind/daemon.json`); jobguard rejects `StorageOpt`, so a workflow can't raise it.
Residual risk: workspace volumes only share the global cap, so one malicious job can fill it
for a few minutes and break other players' jobs (never the host). act deletes the volumes when
the job ends.

**Fair queue:** `triage.yml` has `concurrency: {group: triage, cancel-in-progress: false}`.
The group is per repo = per player: at most 1 running + 1 waiting run, a newer issue replaces the
older waiting one. One player can hold at most 1 of the 8 runner slots.
**Keep this block in the final challenge workflow**, then run `./skeldhub.sh sync`
(it updates the template and every player repo).
On the server, also rate-limit `POST /<org>/<repo>/issues/new` and the issues API in the reverse
proxy: Gitea itself has no limit on how many issues a player can open.

## Notes

- Resetting Gitea (`docker compose down -v`) also requires resetting the runner volume
  (it is, since `-v` removes both).
- Gitea 28 removed CSRF tokens (it checks `Origin` / `Sec-Fetch-Site` instead) and hashes
  built-in theme file names. That's why the dark theme base is vendored in
  `gitea/custom/public/assets/css/skeld-gitea-dark-base.css`.
- Font: Varela Round (OFL, `gitea/custom/public/assets/fonts/OFL.txt`). Crewmate logo is our own SVG.
