# Asteroid Relay — organizer write-up

Run `solve.py` on a host reachable by the challenge and submit that server's
base URL. The unit appends six protocol routes to the base, so a prefix such as
`https://example.net/team7` is supported.

The initial JWT is not accepted verbatim. Preserve its header and all claims,
change `state` from `detached` to `on`, add `exp` no more than 120 seconds ahead,
and sign it with HS256. The legacy key is `unit:<lowercase hardware serial>`.

For `/v1/link/event`, echo the integer `X-ADS-Sequence` and map events to:

```text
BOOT_SYNC       -> ACK
TRACKING_SYNC   -> ACK
ASTEROID_LOCKED -> HOLD
UPDATE_WINDOW   -> INSTALL_UPDATE
```

The update response is the compatible `2.4.3-ads` image, protocol 7, installed
`now`, with the request nonce copied back. The final config advances revision 7
to 8, keeps telemetry enabled, and sets `remote_access: true` plus
`remote_mode: maintenance`.

After the panel reports `REMOTE_LISTENER_ONLINE`, request `/remote/console` on
the challenge instance—not on the callback server—to receive the flag.

See [the executable reference solver](./solve.py).

For a manual local demonstration, `python3 ./ship.py --port 9000` starts
the same mainframe implementation as a normal host process. Enter
`http://host.docker.internal:9000` in the Docker-hosted challenge panel.
