# Maintenance flight image

`recorder-reader.bin` is a bare Cortex-M payload built for the flight slot
(`0x000B0000`). Linked entry is `0x000B0050`. Once the boot chain runs a
trusted flight image that includes this payload, it can reach the isolated
flight-data recorder.

This file is **not** a complete slot image by itself — see `PROTOCOL.md` for
the flight header layout the vehicle expects.
