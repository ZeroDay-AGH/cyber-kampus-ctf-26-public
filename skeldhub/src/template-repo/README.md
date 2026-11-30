# The Skeld: Comms relay

Since the last refit, every crew report goes through Comms to MIRA HQ.

Found a problem on the ship? **Open an issue.** The Comms triage pipeline
(`.gitea/workflows/triage.yml`) picks up every new report automatically and
dispatches the crew.

## Report format

Write the report in the issue body, one field per line:

```
Room: Electrical
Suspect: Red
Details: lights were cut and someone vented
```
