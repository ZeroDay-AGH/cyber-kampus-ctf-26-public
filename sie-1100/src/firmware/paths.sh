#!/bin/bash

FIRMWARE_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$FIRMWARE_DIR/.." && pwd)
BUILD_DIR=${BUILD_DIR:-"$ROOT/build"}
[[ "$BUILD_DIR" = /* ]] || BUILD_DIR="$ROOT/$BUILD_DIR"
FIRMWARE_OUT=${FIRMWARE_OUT:-"$BUILD_DIR/firmware"}
[[ "$FIRMWARE_OUT" = /* ]] || FIRMWARE_OUT="$ROOT/$FIRMWARE_OUT"
export BUILD_DIR FIRMWARE_OUT
