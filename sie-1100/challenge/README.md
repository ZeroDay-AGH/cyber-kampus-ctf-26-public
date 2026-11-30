# SIE-1100

## The appliance

**SIE-1100** is a single-port serial-to-Ethernet converter. It bridges a
RS-232/RS-485 field device to an Ethernet network and is sold as a sealed
unit with a web technician interface.

You have one. It is running, and it is on the network.

Here is what is on your bench:

- the **appliance disk image** — a raw, unencrypted image, exactly
  what came out of the unit
- the **technician login**, printed on the quick-start card

Go and see what it does. The unit is not sealed as well as it looks:
more than one account on it is worth reaching, and each holds a flag.

---

## Package

```text
sie-1100/
├── README.md
├── SHA256SUMS
└── appliance/
    └── appliance.img       # raw disk image, unencrypted
```

## The Device Under Test
```text
user:     technician
password: sie-1100
```

The interface is a technician console. Everything it offers is there to
be read and used.
