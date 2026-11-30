#!/bin/sh
# One-time key ceremony for the "o2 filter maintenance" job.
# pub.pem stays with the sealer. priv.der goes down the vent with me and
# must NOT ship in the image -- the crew can never be allowed to unseal.
set -eu
cd /opt/o2
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -outform DER -out priv.der
openssl pkey -inform DER -in priv.der -pubout -out pub.pem
chmod 600 priv.der
