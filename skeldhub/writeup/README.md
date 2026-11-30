# SkeldHub writeup

Every player gets read-only access to a private repository on SkeldHub (Gitea).
Opening an issue starts the `Comms triage` workflow
(`.gitea/workflows/triage.yml`) on the shared Actions runner. The flag is the
repo secret `FLAG`, available only inside the job and masked as `***` in logs.

## Vulnerability


**Step 1 – Parse report**:

```sh
echo "$BODY" > report.txt
ROOM=$(cat report.txt | grep "Room:" | cut -d " " -f2)
echo "ROOM=$ROOM" >> "$GITHUB_ENV"
```
The bug is the write to `$GITHUB_ENV`: `grep "Room:"` returns every matching line, so a
report with two `Room:` lines makes `$ROOM` multi-line. `echo "ROOM=$ROOM"` then
writes a second, standalone line into the env file, which Actions parses as
another `KEY=VALUE`. This means we can set any environment variable for the
next step.

**Step 2 – Dispatch crew** 

has `FLAG` in its env and runs a non-interactive
bash explicitly:

```sh
bash -c 'echo "Crew dispatched to $ROOM."'
```

A non-interactive bash sources the file named by `BASH_ENV` before it runs anything.

More info: https://hacktricks.wiki/en/linux-hardening/linux-basics/linux-environment-variables.html#bash_env--env

## Exploitation

`report.txt` contains our own report, so we point `BASH_ENV` at it and make our report double as a shell script. Issue body:

```
Room: asdf
Room: BASH_ENV=report.txt
echo $FLAG | base64

```

- Two `Room:` lines -> `$ROOM` is multi-line -> the second one injects
  `BASH_ENV=report.txt` into `$GITHUB_ENV`. `cut -d " " -f2` of
  `Room: BASH_ENV=report.txt` is exactly `BASH_ENV=report.txt`.
- When step 2 starts bash, it sources `report.txt`, running
  `echo "$FLAG" | base64` inside the step that has `FLAG`.
- Gitea masks the raw flag as `***`, so we print it base64-encoded and decode it locally.

Then we read the flag from the run log on the Actions tab.

