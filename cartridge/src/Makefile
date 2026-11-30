# Builds the handout and the release zip. Needs python3 (stdlib only) and zip.
# The build solves the rooms and emulates a lot of checks; it takes ~30 s.
all: ../challenge/cartridge.pdf ../release/cartridge.zip

../challenge/cartridge.pdf: build.py game.py gen.py loot.py asm.py vm.py vmspec.py levels.py cartcrypto.py engine.py pdfgen.py flag.txt
	mkdir -p ../challenge
	python3 build.py $@

../release/cartridge.zip: ../challenge/cartridge.pdf
	mkdir -p ../release
	rm -f $@
	cd ../challenge && zip -X -q ../release/cartridge.zip cartridge.pdf

check: ../challenge/cartridge.pdf
	python3 ../writeup/solve.py ../challenge/cartridge.pdf

clean:
	rm -rf __pycache__ ../challenge/cartridge.pdf ../release/cartridge.zip

.PHONY: all check clean
